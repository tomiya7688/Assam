# Runtime helper contract (hcall calling convention and conformance)

Language: [日本語（正本）](../../jp/設計/ランタイムhelper契約.md) | English

Related Issue: #64 (follows #3 and #4). Decisions: PRO-47 to PRO-51 ([decision log](decision-log.md)).

> The Japanese text is canonical. If the two differ, the Japanese text governs.

## 0. Summary

- **Purpose**: Define the registered helpers that Core v1's `hcall imm` calls. For each helper, define the identifier, revision, arguments and results. Also define the clobber set, memory effects and failure state. Describe a plan to verify a minimal registered helper. The plan runs on the reference VM and on the three required ISAs (x86-64, ARM64, RISC-V).
- **Status**: Adopted and implemented. The implementer (Claude) approved the design on 2026-12-15 and recorded it as PRO-47 to PRO-51. The work units H1 to H4 in §11 are implemented. Q15 and Q17 remain open (§10). §12 compares the alternatives.
- **Last confirmed**: 2026-12-24
- **Related**: [Core semantics §5](core-semantics.md) defines `hcall`. [target translation](target-translation.md) covers `abi_helper`. [registry and conformance](registry-and-conformance.md) gives the corpus format. See also [implementation plan](implementation-plan.md).

Core gains no high-level semantics. Checked arithmetic, limb arithmetic and allocation are handled in one of two ways. They are either lowered ([Core semantics §4](core-semantics.md)) or given as meanings of registered helpers. The Core v1 instruction set and trap kinds do not change.

## 1. Responsibility boundaries

| Item | Owner | Section |
| --- | --- | --- |
| What a helper does (its meaning) | Each entry in the registry. Bitlang Low's semantic definitions are adopted at registration time (§2) | §2, §10 |
| Identifier space, revisions and the registered set | Assam (the registry; an input of the execution instance) | §2 |
| Calling convention (arguments, results, clobber, status) | This document (Assam Core/ABI) | §3 |
| Behaviour on failure (whether it traps) | This document. Helpers never trap; lowering turns a status into `trap` | §4 |
| Limbs, descriptors, identity, zero-payload | The Bitlang backend. Core and helpers see only addresses and bytes | §5 |
| Trap decision and side-effect order of an instruction | Core (PRO-13: decide the trap first, then commit) | §4 |
| Mapping on a target | The ISA adapter ([§8](#8-target-mapping-proposal)). Implemented in H3 | §8 |

## 2. Identifiers, revisions and registration

- **Identifier**: the `imm` of `hcall imm` is an unsigned 32-bit value in `[0, 2^32-1]`. [Core semantics §4](core-semantics.md) gives the immediate ranges.
- **Revision**: a registry entry is immutable. Changing its contract (arguments, results, clobber, memory effects or statuses) allocates a **new identifier**. The revision is not encoded in the instruction, so the encoding of `hcall` does not change.
- **Registered set**: given as the input `helpers` (a list of registered identifiers) of the execution instance. The Core v1 base has no registered helper. When `helpers` is empty, every `hcall` is an `unknown_helper` trap, which is the current behaviour (PRO-13 and PRO-43).
- **`environment.helpers` in conformance cases**: accepted from H2. The published schema `conformance-case-v1.schema.json` adds it as an optional key (Q18, §7.3). The loader and the schema accept the same range: Core execution cases only, with unique integers in `[0, 2^32-1]`. The registered set is passed to the Core VM as an argument.
- **Reserved test range**: `0xFFFF0000` to `0xFFFFFFFF` is reserved for conformance verification (§6). Product helpers must not use it.
- **Location of the registry**: a machine-readable data file, decided in H1.
  - Data file: `assam/data/runtime_helper_registry.json`.
  - Implementation: `assam/runtime_helpers.py`.
  - Each entry has an integer identifier, a name, a revision, arguments, results, clobber, memory effects and statuses.
  - It is separate from the instruction registry (`instruction_registry.json`). Core v1 instructions and trap kinds do not change.

### 2.1 Comparison with the existing Bitlang Low contract

The runtime-helper ABI of Bitlang Low is in `docs/runtime-helper-abi.md` (a Draft, read on 2026-12-15). It defines the following operations **by meaning**.

- `memory_alloc(byte_count, alignment)`, `memory_try_alloc` and `memory_free`
- a trap helper, which does not return. Its reason categories are overflow, division by zero, invalid shift and bounds. The others are invalid conversion, initialization re-entry and allocation failure.
- arbitrary-width numeric and string helpers, which are said to follow the same rules

The draft has **no numbering table, no revision scheme, no register mapping and no clobber sets**. It says that the ABI comes from the selected target descriptor or runtime profile. The statement in Core semantics §5 that "helper numbers follow the Bitlang Low ABI" therefore assigns no numbers today. This document corrects it. Assam defines the identifier space and the calling convention. The meaning of each helper is fixed when it is registered. Operations whose Bitlang meaning is not settled (such as allocation) get no identifier yet. They are handled in Q15 (§10).

## 3. Calling convention

- **Arguments**: `r1` to `r6`, each 64 bits. A helper does not read unused arguments.
- **Results**: `r1` and `r2`, each 64 bits.
- **Clobber**: a helper may write only `r1` and `r2` (clobber set ⊆ {r1, r2}). `r3` to `r31` keep their values across the call. `r0` reads as 0 and writes to it are discarded ([Core semantics §1](core-semantics.md)).
- **Status**: a helper that can fail uses `r1` as a status. `0` means success and any non-zero value means failure (the values are given per entry). On failure `r2` is `0` by contract. Success or failure is decided from `r1` alone.
- **Linkage**: a helper does not write `r31` and does not branch. It does not re-enter Core code, so `hcall` does not nest.
- **Memory effects**: each entry declares the byte ranges it reads and writes, as expressions of its arguments. Each range must lie within `[0, memory_bytes)`. The computation detects wrap-around, in the same way as the check of `ea + w` in [Core semantics §1.1](core-semantics.md).
- **Check, then commit**: a helper completes all checks before it writes anything (PRO-13). When the status is non-zero the helper changes no memory.
- **Determinism**: the same inputs and the same memory give the same results. There is no dependence on time, random numbers or host I/O (v1).

## 4. Failure and trap state

| Event | Result | Side effects | Decided by |
| --- | --- | --- | --- |
| `imm` is not in the registered set | `unknown_helper` trap (existing) | None (PRO-13) | Core |
| Argument out of range, overlapping, or too long | `status ≠ 0` (given by the entry's table) | None (check, then commit) | helper |
| Internal failure of the helper (for example, out of resources) | `status ≠ 0` | None | helper |
| The caller treats a status as failure | An ordinary Core instruction (`brnz` to a `trap <code>`) | Follows the instruction rules | lowering |

- **Helpers do not trap directly** (v1). Trap kinds form a fixed enumeration (PRO-06), and their numbers are an append-only compatibility contract (PRO-19). Adding a trap kind for helper failures would require a revision of the registry. It would also require a change to the ISA trap encoding (PRO-37) and to every implementation. Returning a status avoids all of these.
- **Bitlang trap reasons** (overflow, bounds and so on) are carried as `explicit` codes by lowering. Q17 (§10) decides the codes.
- **State on a trap**: both `unknown_helper` and a status ≠ 0 leave memory and registers unchanged. The only exception is the status and result written to `r1` and `r2`. The values of `r1` and `r2` on a status ≠ 0 are given by the entry's table.

## 5. Arbitrary-precision integers, descriptors and zero-payload (responsibility boundary)

- **Limb**: an unsigned 64-bit word. Index 0 is the least significant.
- **Descriptor**: a structure with fixed offsets that the Bitlang backend defines. Candidate fields are `data` (address), `len` (logical limb count), `cap` (physical capacity) and `flags`. A helper receives the address of a descriptor as an argument. The layout is written in that helper's entry. The v1 test helpers (§6) use no descriptors.
- **Logical index and physical size**: a helper checks ranges against `len` (the logical limb count). It never uses a stride or a physical size as an index ([Core semantics §4](core-semantics.md) gives the same rule for zero-payload).
- **Zero-payload**: when `len = 0`, `data` is not accessed, so it may be an invalid address. The helper reads and writes no memory and returns `status = 0` when the arguments are otherwise valid. `assam.test.copy_checked` in §6 is the case that verifies this rule.
- **Identity, references and borrows**: a helper does not interpret identity. It returns an address only where its entry says so. Identity is kept and tracked by the Bitlang backend. Core has no notion of arrays or references ([Core semantics §4](core-semantics.md)).

## 6. Minimal registered helpers (for testing)

The set verified on the targets is limited to two helpers. Both cover side effects, failure and clobber rules. Large operations such as allocation are excluded because they need heap state.

### H-1 `assam.test.add_carry` (identifier `0xFFFF0001`, revision 1)

- Arguments: `r1 = a`, `r2 = b` (unsigned 64-bit)
- Results: `r1 = (a + b) mod 2^64`, `r2 = carry` (`0` or `1`)
- Status: none (always succeeds; `r1` is a result, not a status)
- Memory: neither read nor written
- Clobber: `r1`, `r2`

### H-2 `assam.test.copy_checked` (identifier `0xFFFF0002`, revision 1)

- Arguments: `r1 = dst`, `r2 = src`, `r3 = len` (bytes, `0` to `256` inclusive)
- Results: on success `r1 = 0` and `r2 = len`. On failure `r1 = status` and `r2 = 0`.
- Status: `0` success; `1` `len > 256`; `2` out of range; `3` overlap.
  - `2`: when `len > 0`, `[src, src+len)` or `[dst, dst+len)` does not lie within `[0, memory_bytes)`, including wrap-around.
  - `3`: when `len > 0` and `src < dst + len` and `dst < src + len` (half-open interval intersection).
    - Adjacent ranges (for example `dst = src + len`) do not overlap.
    - Identical ranges overlap.
- Order of checks: `len`, then the ranges (`src`, then `dst`), then overlap. The first failing check gives the status.
- Memory: only when `len > 0` does it read `[src, src+len)` and write `[dst, dst+len)`. The write happens once, after all checks. When the status is non-zero there is no write.
- Boundary cases to verify: with `len = 0` and out-of-range addresses, `status = 0` (zero-payload). `len = 256` succeeds. `len = 257` gives `status = 1`.
- Clobber: `r1`, `r2`. The arguments `r3` to `r6` are unchanged after the call.

## 7. Verification plan

The reference is the observation of the reference VM (registers, the sha256 of memory and the trap). The other part of the reference is the shared corpus ([registry and conformance §3](registry-and-conformance.md)).

### 7.1 Reference VM (H1, H2)

- Make the Core VM take `helpers` as an input. The default is empty, and with an empty set the results are the same as today.
- Add the following to the corpus (added in H2: 18 cases `core1-helper-*.json` under `examples/conformance/cases/`, for example `core1-helper-clobber-add-carry`, `core1-helper-unregistered-copy-checked` and `core1-helper-empty-set`):
  - Success: H-1 results with `carry` of both `0` and `1`; the H-2 success and its `r2`.
  - Unregistered: identifiers that are not in `helpers` (kept by the existing `core1-hcall-unregistered` and `core1-hcall-max`).
  - Invalid arguments: H-2 with `status 1`, `2` and `3`.
    - Each case compares `memory_sha256` with the initial value, to confirm that nothing was written.
    - Each case also checks `r1 = status` and `r2 = 0`.
  - Zero-payload: H-2 with `len = 0` and an out-of-range address.
  - Clobber: after H-1 and H-2, `r3` to `r31` (including `r3` to `r6`) match their values before the call.
  - Handling of failure: a program branches on the status with `brnz` into `trap explicit`. The trap kind is `explicit`, and there is no side effect.

### 7.2 Three required ISAs (H3)

- The target tables (x86-64, ARM64, RISC-V) lower `hcall` following the mapping in §8. PowerPC64 rejects a registered-id `hcall` (see §8 and Q16).
- Add programs that contain H-1 and H-2 to the L4 differential check (translation equivalence). The verification harness alone supplies the test implementations of `assam_helper_<id>`. They are not part of a product runtime.
- x86-64 runs natively with `gcc` and `as` on Linux (CI). The test helper is defined in the C driver as `assam_helper_<N>` (SysV). Guest memory is passed through driver globals (base address and size). On a local Windows (AMD64) host the check is skipped; the Cygwin gcc, which uses another ABI, is not used.
- ARM64 and RISC-V run on emulators (Unicorn). The helper is a stub that only does `ret`. A code hook at the stub address computes the §6 results, writes r1 and r2 (x0/x1, a0/a1), and writes markers into the caller-saved registers that are not results (ARM64 x2–x17, RISC-V a2–a7 and t0–t6). Guest memory is read and written through the hook closure, and the stub returns with `ret`.
- The registered set is given per check (H3: `HELPER_SET` = `0xFFFF0001`, `0xFFFF0002`). A number outside the set still lowers to `unknown_helper`. The reference VM runs with the same set.
- The check compares reserved-register values before and after the run, counts the stub calls, and compares each observation (status, registers, memory sha256) with CoreVM.
- Observations are compared in the existing form (status, registers and the sha256 of memory).

### 7.3 Corpus format

- `environment.helpers` (optional, an array of identifiers) was added in H2. The unknown-key rejection stays for every other key; this key alone is optional. It is allowed only in Core execution cases, and rejected for parse cases and the full profile.
- Existing cases do not change (omitting `helpers` gives the current behaviour).
- Delivery to external implementations: unless an external runner declares `helpers_supported`, it does not receive cases with this key. The runner skips them and lists them in `skipped` in its report (Q18, §10).

## 8. Target mapping (proposal)

The mapping of `hcall` uses the target table's `abi_helper` ([target translation](target-translation.md), symbol `assam_helper_<id>`). The call proceeds as follows.

1. Place the current values of the Core registers as the default mapping gives (in registers or frame slots; [PRO-30](decision-log.md)).
2. Read all the argument values `r1` to `r6` into temporary storage (scratch or a frame slot) first. Then place them in the target's helper argument registers. Do not write an argument register before every argument is read.
   An argument register can hold another Core register. For example, `rdx` on x86-64 is both the third argument and the second result.
3. Save before the call, and restore after it, every call-preserved register that holds a Core register. The results `r1` and `r2` are excluded.
4. Call `assam_helper_<id>` using the target's own calling convention, including stack alignment.
5. Move the results into the locations that `r1` and `r2` map to. Write results back only after the call. The helper reads only the values at the time of the call, so the write-back order does not affect it.

| Target | Arguments | Results | Note |
| --- | --- | --- | --- |
| x86-64 (SysV) | `rdi`, `rsi`, `rdx`, `rcx`, `r8`, `r9` | `rax`, `rdx` | Core registers are read from frame slots |
| ARM64 (AAPCS64) | `x0` to `x5` | `x0`, `x1` | The helper preserves `x19` to `x28` |
| RISC-V (psABI) | `a0` to `a5` | `a0`, `a1` | As for ARM64 |
| PowerPC64 | Not in scope | Not in scope | An `hcall` with a registered identifier is rejected as `unsupported` (Q16). An unregistered identifier stays `unknown_helper`. PowerPC64 stays a test-only subset interpreter; translation to real hardware is out of scope |

Except for the test helpers, the target runtime (Bitlang side) provides the product helper implementations. The Assam translator only declares their symbols.

Implementation (H3): the lowering is in `assam/translator/helper_abi.py` (`lower_helper_call`, `expand_with_helpers`). The shipped tables do not change. Only a test that passes a non-empty set uses it ([decision PRO-52](decision-log.md)). An `hcall` whose number is in the registered set, on the last instruction, lowers to the `invalid_jump_target` trap without a side effect, as in the VM. A number outside the set lowers to `unknown_helper` even on the last instruction (the same order as the VM).

Implementation (H4): `MappingExpander` takes the registered set `helpers` (default empty). `expand` lowers only an `hcall` whose number is in `helpers`. If the target has no helper ABI (`has_helper_abi`), the `hcall` is rejected as `unsupported` (`UnsupportedCoreInstruction`), even on the last instruction. An `hcall` whose number is not in `helpers`, and an empty set, still lower to the table's `unknown_helper` trap ([decision PRO-53](decision-log.md)). `expand_instruction` keeps the table-only path (the register-allocation candidate check uses it).

Exception (custom-fpga-mini-v1): this shipped table declares `hcall` as `unsupported`. So an unregistered id and an empty set also produce the table's `unsupported` error, not the `unknown_helper` trap. The shipped table is not changed (PRO-52). A registered id is rejected by the ABI check before the table is consulted (PRO-53).

## 9. Why Core does not gain high-level semantics

- Core v1 is fixed at 29 instructions (PRO-28 and PRO-29). Checked arithmetic, limb arithmetic and allocation are expressed by lowering or as helper meanings (DEC-09).
- Helpers can be added by registration, so the instruction set and trap kinds of Core need not change.
- Limiting the test helpers to pure functions or check-then-commit operations is one way to keep the check small. The differential check runs between the reference VM and the three ISAs.
- Operations that keep heap state, such as allocation, differ widely between targets. They are not chosen as the first registered helper.

## 10. Open items

| ID | Question | Recommendation | Blocks |
| --- | --- | --- | --- |
| Q15 | The rule for assigning identifiers to Bitlang Low's semantic helpers (allocation and arbitrary-width numerics), and the layout of descriptors | After the Bitlang owner settles the meaning, add the helper to the registry. Identifiers never change | Implementation WPs for allocation and numeric helpers. H1 to H4 are not blocked |
| Q16 | How the translator receives the registered set, and how a program with a registered identifier is handled on a target without an adapter | Add the registered set to the translator's input. On a target without an adapter, reject with an `unsupported` diagnostic (do not silently fall back to `unknown_helper`). An empty set keeps the PRO-43 behaviour | H4 (resolved, PRO-53) |
| Q17 | The table that maps Bitlang trap reasons (overflow, bounds and so on) to Core trap codes | Keep the table outside the registry and give each reason a fixed code. Codes are an append-only compatibility contract | The trap-mapping implementation WP |
| Q18 | How to add the `helpers` key to the existing conformance-case schema, when third-party implementations reject unknown keys | Add it as an optional key, leave existing cases unchanged, and do not send new cases to old runners (resolved in H2) | H2 (resolved) |

## 11. Implementation work units (proposal)

| WP | Title | Issue | Prerequisites | Content |
| -- | ----- | ----- | ------------- | ------- |
| H1 | Registry and the helper set of the reference VM | #64 | B4, B5 | Machine-readable registry, the `helpers` input, reference implementations of H-1 and H-2. An empty set keeps today's behaviour |
| H2 | Corpus for the test helpers | #64 | H1 | The cases in §7.1 and the schema addition for `environment.helpers` (Q18) |
| H3 | `hcall` mapping for the three ISAs and the test harness | #64 | H1, C2, C4 | The mapping in §8, the helper implementations in the harness, and additions to L4 |
| H4 | Translator input of the registered set, and rejection on PowerPC64 | #64 | H3 | Q16. Update the wording of PRO-43 |

The work-unit split is listed in [implementation plan §2](implementation-plan.md). Q15 and Q17 are handled in separate Issues, since they wait for decisions on the Bitlang side.

## 12. Comparison of design alternatives

Three shapes for the call contract were compared. Alternative A is adopted.

| Alternative | Content | Advantages | Disadvantages |
| ----------- | ------- | ---------- | ------------- |
| A (adopted) | Fix arguments to `r1` to `r6` and results to `r1` and `r2`. Keep identifiers and contracts in a JSON file separate from the instruction registry | Passing arguments needs no guest memory, so a pure helper does not touch memory. The contract lives in one place, shared by the reference VM and each ISA. Shipped mapping tables do not change | At most six arguments and two results. Larger inputs must be passed, per helper, as a structure in memory (a descriptor) |
| B | Pass the address of an argument block in `r1`, and keep arguments and results in guest memory | No limit on the number of arguments. Adding arguments does not change the calling convention | Every call needs rules for the block's range, overlap and partial writes. Even a pure helper has memory effects. Lowering emits more instructions |
| C | Write each helper's argument assignment in `abi_helper` of the target mapping tables | Each target can assign freely | The same contract is duplicated in every table and mismatches are hard to detect. Shipped tables must change, and an unregistered identifier becomes a link failure (contradicts PRO-43 and PRO-52) |

Reasons for adopting A:

- The rules for side effects and failure (PRO-13, PRO-48) can be stated in the smallest scope.
- The three required ISAs can handle six integer arguments and two results in registers (§8).
- A helper that needs more arguments can take a descriptor address as an argument in its own entry only (§5). The overall convention does not change.
- It does not contradict the existing decisions (PRO-43, PRO-47 to PRO-53).
