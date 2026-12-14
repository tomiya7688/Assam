---
name: assam-target-mappings
description: Validate Assam Core v1 declarative target mapping tables when changing target files, their schemas, or checker behavior.
---

# Assam target mappings

Use only for Core target coverage/mapping work. Follow the repository [workflow](../../../doc/jp/ワークフロー/ワークフロー.md) for Git, PR, CI, and review; this skill covers the target-specific checks.

1. Search for the affected architecture/profile pair, then read only its mapping table, relevant [registry](../../../assam/data/instruction_registry.json) entries, schema, and tests. The [mapping guide](../../../doc/jp/ターゲット対応表の書き方.md) is the canonical design context. Check `assam/translator/` only when changing checker behavior.
2. Run `python tools/check_target_tables.py`; x86-64, AArch64, and RISC-V must not leave an ordinary instruction `unsupported`.
3. For a changed table, run `python -m assam.cli target-show <mapping.json>` and `python -m assam.cli target-diff <before> <after>`.

These checks prove registry references, structure, and declared coverage only. They do **not** prove executable translation or semantic equivalence; report those separately. Run the focused target tests and the repository test suite before PR.
