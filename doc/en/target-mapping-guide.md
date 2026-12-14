# Writing a target mapping table

This guide is for people who write a mapping table that lowers Core v1 instructions to a custom, FPGA, or existing ISA. The rationale is in [Target translation](design/target-translation.md) and [Target expressiveness](design/target-expressiveness.md). The Japanese text is canonical.

## Summary

- A mapping table is JSON. For each of the 29 Core v1 instructions it declares either an expansion (`sequence`) or a reason it is not supported (`unsupported`).
- A Core instruction with no declaration fails the coverage check.
- A table for a required target (`architecture` of `x86-64`, `aarch64`, or `riscv64`) cannot mark an ordinary instruction `unsupported`. `hcall` (`abi_primitive`) is the exception.
- The shape is in [`assam/data/target-mapping-v5.schema.json`](../../assam/data/target-mapping-v5.schema.json). The version gates (2, 3, 4, 5) and their meanings are checked by the loader (`assam/translator/mapping_loader.py`).
- Example: [`examples/targets/custom-fpga-mini-v1.mapping.json`](../../examples/targets/custom-fpga-mini-v1.mapping.json), a minimal custom target.

## 1. Overall shape

```json
{
  "schema_version": 4,
  "core_profile": {"name": "Assam Core", "version": "1"},
  "registry_schema_version": 3,
  "target": {"architecture": "...", "profile": "...", "byte_order": "little"},
  "resources": {"scratch": [...], "reserved": [...], "register_map": {"r1": "..."}},
  "mappings": [ {"target_mapping_id": "assam.core.1.add", "variants": [...]} ]
}
```

- `target`: `architecture` and `profile` are required. `byte_order`, `unaligned_access`, `branch_delay_slots`, `features`, and `conditions` are optional.
- `resources`: `scratch` names that the expansion may use freely, `reserved` names that Core does not use, and `register_map` from Core registers (`r1` to `r31`) to target names.
- `mappings`: one entry per Core instruction. The `variants` are tried in order, and the first whose `when` holds is used.

## 2. Sequence items

Each item is one of the following.

| Item | Form | Meaning |
| --- | --- | --- |
| Instruction | `{"opcode": "...", "operands": [...]}` | one target instruction |
| Label | `{"label": "L0.done"}` | local label, valid only inside this expansion |
| Trap | `{"trap": "div_by_zero"}` | number passed to the ABI trap helper (`TRAP_IDS`) |
| ABI helper | `{"abi_helper": {"kind": "core_imm", "index": 0}}` | calls the ABI helper |
| Delay slot | `{"delay": "nop"}` | delay slot after a branch (only when `branch_delay_slots` is 1) |

Operands are references:

- `core_reg`, `core_slot`, `core_imm`, `core_label`, `scratch`: `index` is the position of the Core operand.
- `target_reg`: a target register name written directly.
- `imm`: an integer immediate. `local_label`: a local label name. `abi`: `frame`, `memory_base`, or `memory_limit`. `cond`: a comparison condition name.

One Core instruction may expand to at most 32 items (labels excluded).

## 3. Conditional branches (cond)

Core comparison conditions are `eq`, `ne`, `lt`, `ge`, `ltu`, and `geu`. Their spelling on the target is declared in `target.conditions` (for example `"ltu": "lo"`). They are used in an instruction-name template such as `"b.{cond}"`, or as a `{"kind": "cond", "name": "lt"}` operand.

## 4. Conditional variants (when)

- `imm_fits_signed`: `{"operand": 2, "bits": 12}`. Holds when the immediate fits in `bits` signed bits.
- `same_register`: `{"operands": [0, 1]}`. Holds when two register operands are the same register.
- `target_has`: `{"feature": "div_native"}`. Holds when the target declares that feature.
- `target_is`: one target setting, such as `{"byte_order": "big"}`.

If no variant holds, the expansion fails.

## 5. Unsupported instructions

Write the reason as a string in `unsupported`. Expanding such an instruction raises `UnsupportedCoreInstruction` with the reason. A variant cannot have both `sequence` and `unsupported`.

## 6. Frame mode (schema 4)

A target that lacks registers can keep the Core registers in an ABI frame (an array of 8-byte slots in memory).

- `resources.abi`: `frame` (the frame base), `memory_base` (the host address of guest address 0), and `memory_limit` (the size of guest memory).
- A table that uses the frame leaves `register_map` empty. Operands are written `{"kind": "core_slot", "index": 1}`, and the expander computes the address `frame + 8*(n-1)`.
- Reads of r0 use slot `-8` (zero), and writes use slot `-16` (a sink) (PRO-31).

## 7. Checks

| Stage | What is checked | Where |
| --- | --- | --- |
| Shape | key names and types | JSON Schema (`tests/test_target_mapping_schema.py`) |
| Version and meaning | per-version rules, resource conflicts, references, expansion limit | the loader (`TargetMappingLoader`) |
| Coverage | all 29 instructions are declared, and required targets have no `unsupported` ordinary instruction | `tools/check_target_tables.py` (CI) |
| Expansion | expansion of representative programs | each table's tests (L3) |
| Execution | the expanded program gives the same observation as the reference VM | x86-64 natively; ARM64, RISC-V, and PowerPC64 under an emulator (L4) |

A table that passes the shape and coverage checks is not thereby equivalent. Only tables with L4 checks have been run.

## 8. After writing the table

1. Put it in `examples/targets/` as `<target>-v1.mapping.json`. The coverage gate checks it automatically.
2. Under `tests/`, write tests for the expansion of representative programs (L3) and for the unsupported and unmapped errors.
3. Update the decision log and the implementation plan status.
