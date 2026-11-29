"""RISC-V RV64IM v1対応表(examples/targets/riscv64-rv64im-v1.mapping.json)のL1〜L3検査。

L1: loaderが受理する。L2: 全Core v1命令が宣言されている。L3: 代表programの展開結果が期待と一致する。
意味の等価性(L4)は主張しない(qemu実行は未実施)。
"""

import unittest
from pathlib import Path

from assam.core_parser import CoreParser
from assam.translator import (
    MappingExpander,
    TargetMappingLoader,
    TranslationCoverage,
    TranslationError,
    UnsupportedCoreInstruction,
)

TABLE = Path(__file__).resolve().parents[1] / "examples/targets/riscv64-rv64im-v1.mapping.json"


def expand(text):
    mapping = TargetMappingLoader().load(TABLE)
    return [(i.opcode, i.operands) for i in MappingExpander(mapping).expand(CoreParser().parse(text))]


class RiscvTableTest(unittest.TestCase):
    def test_l1_loader_accepts_table(self):
        mapping = TargetMappingLoader().load(TABLE)
        self.assertEqual(mapping.target["architecture"], "riscv64")
        self.assertEqual(mapping.target["byte_order"], "little")

    def test_l2_every_core_v1_mnemonic_is_declared(self):
        report = TranslationCoverage().report(TargetMappingLoader().load(TABLE))
        self.assertEqual(report["missing"], [])
        self.assertEqual(len(report["in_scope"]) + len(report["unsupported"]), 46)

    def test_unsupported_entries_state_a_reason(self):
        report = TranslationCoverage().report(TargetMappingLoader().load(TABLE))
        self.assertIn("divu", report["unsupported"])
        self.assertTrue(all(reason for reason in report["unsupported"].values()))

    def test_l3_golden_program(self):
        text = (
            "start:\n"
            "const r1, 5\n"
            "const r2, 4096\n"
            "seq r3, r1, r2\n"
            "brz r3, start\n"
            "mov r4, r0\n"
            "beq r1, r2, start\n"
            "hcall 7\n"
            "jump start\n"
        )
        self.assertEqual(expand(text), [
            ("li", ("x1", 5)),
            ("li", ("x7", 4096)),
            ("xor", ("x5", "x1", "x7")),
            ("seqz", ("x8", "x5")),
            ("beq", ("x8", "x0", "start")),
            ("mv", ("x9", "x0")),
            ("beq", ("x1", "x7", "start")),
            ("assam_helper", (7,)),
            ("j", ("start",)),
        ])

    def test_unsupported_core_instructions_are_explicit(self):
        for text in ("const r1, 9\ndivu r2, r1, r1\n", "const r1, 0\njr r1\n", "halt\n"):
            with self.subTest(text=text):
                with self.assertRaises(UnsupportedCoreInstruction):
                    expand(text)

    def test_load_checks_wrap_and_memory_limit_before_access(self):
        # ea=base+off、end=ea+w。end<eaなら折返し、memory_limit<endなら範囲外。どちらもアクセス前にtrap
        self.assertEqual(expand("ld32s r2, r1, 8\n"), [
            ("addi", ("x5", "x1", 8)),
            ("addi", ("x6", "x5", 4)),
            ("bltu", ("x6", "x5", "L0.oob")),
            ("bltu", ("x3", "x6", "L0.oob")),
            ("lw", ("x7", "x5", 0)),
            ("j", ("L0.done",)),
            ("label", ("L0.oob",)),
            ("assam_trap", (1,)),
            ("label", ("L0.done",)),
        ])

    def test_store_uses_the_same_check_then_sd(self):
        result = expand("st64 r2, r1, 1\n")
        self.assertEqual(result[0], ("addi", ("x5", "x1", 1)))
        self.assertEqual(result[4], ("sd", ("x7", "x5", 0)))

    def test_large_offsets_are_materialized_first(self):
        result = expand("ld8u r2, r1, 100000\n")
        self.assertEqual(result[0], ("li", ("x5", 100000)))
        self.assertEqual(result[1], ("add", ("x5", "x5", "x1")))

    def test_registers_beyond_the_table_are_rejected(self):
        with self.assertRaisesRegex(TranslationError, "r27 is not mapped"):
            expand("const r27, 1\n")


if __name__ == "__main__":
    unittest.main()
