"""PowerPC64 ELFv2(BE)の対応表v3(examples/targets/powerpc64-elfv2-v1.mapping.json)のL1〜L3検査。

L1: loaderが受理。L2: 全Core v1命令が宣言されている。L3: 代表Core命令の展開結果が手計算の期待と一致する。
L4(実行等価)は未実施(PowerPCの実行環境がない)。
割当て: Core r1=r3, r2=r4, r3=r5。scratchはr11・r12。
"""

import unittest
from pathlib import Path

from assam.core_parser import CoreParser
from assam.translator import MappingExpander, TargetMappingLoader, TranslationCoverage, TranslationError, UnsupportedCoreInstruction

TABLE = Path(__file__).resolve().parents[1] / "examples/targets/powerpc64-elfv2-v1.mapping.json"


def expand(text):
    mapping = TargetMappingLoader().load(TABLE)
    return [(i.opcode, i.operands) for i in MappingExpander(mapping).expand(CoreParser().parse(text))]


class PowerPcTableTest(unittest.TestCase):
    def test_l1_target_settings(self):
        mapping = TargetMappingLoader().load(TABLE)
        self.assertEqual(mapping.target["byte_order"], "big")
        self.assertEqual(mapping.target["branch_delay_slots"], 0)

    def test_l2_every_core_v1_mnemonic_is_declared(self):
        report = TranslationCoverage().report(TargetMappingLoader().load(TABLE))
        self.assertEqual(report["missing"], [])
        self.assertEqual(len(report["in_scope"]) + len(report["unsupported"]), 46)

    def test_l3_sub_reverses_operands_for_subf(self):
        self.assertEqual(expand("sub r3, r1, r2\n"), [("subf", ("r5", "r4", "r3"))])

    def test_l3_seq_uses_scratch_and_count_leading_zeros(self):
        self.assertEqual(expand("seq r3, r1, r2\n"), [
            ("xor", ("r11", "r3", "r4")),
            ("cntlzd", ("r11", "r11")),
            ("rldicl", ("r5", "r11", 58, 6)),
        ])

    def test_l3_shift_masks_the_count_to_six_bits(self):
        self.assertEqual(expand("shl r3, r1, r2\n"), [
            ("rldicl", ("r11", "r4", 0, 58)),
            ("sld", ("r5", "r3", "r11")),
        ])

    def test_l3_divu_traps_on_zero_divisor(self):
        self.assertEqual(expand("divu r3, r1, r2\n"), [
            ("cmpdi", ("cr0", "r4", 0)),
            ("bne", ("cr0", "L0.nz")),
            ("assam_trap", (0,)),
            ("label", ("L0.nz",)),
            ("divdu", ("r5", "r3", "r4")),
        ])

    def test_l3_divs_handles_minus_one_divisor_without_relying_on_divd(self):
        self.assertEqual(expand("divs r3, r1, r2\n"), [
            ("cmpdi", ("cr0", "r4", 0)),
            ("bne", ("cr0", "L0.nz")),
            ("assam_trap", (0,)),
            ("label", ("L0.nz",)),
            ("cmpdi", ("cr0", "r4", -1)),
            ("bne", ("cr0", "L0.ldiv")),
            ("neg", ("r5", "r3")),
            ("b", ("L0.ldone",)),
            ("label", ("L0.ldiv",)),
            ("divd", ("r5", "r3", "r4")),
            ("label", ("L0.ldone",)),
        ])

    def test_l3_branch_compares_into_cr0(self):
        self.assertEqual(expand("t:\nbltu r1, r2, t\n"), [
            ("cmpld", ("cr0", "r3", "r4")),
            ("blt", ("cr0", "t")),
        ])

    def test_unsupported_and_zero_register_are_explicit(self):
        with self.assertRaises(UnsupportedCoreInstruction):
            expand("const r1, 0\nld64 r2, r1, 0\n")
        with self.assertRaisesRegex(TranslationError, "zero register"):
            expand("mov r1, r0\n")


if __name__ == "__main__":
    unittest.main()
