"""PowerPC64 ELFv2(BE)の対応表(examples/targets/powerpc64-elfv2-v1.mapping.json、枠方式 schema v4)のL1〜L3検査。

L1: loaderが受理。L2: 全Core v1命令が宣言されている。L3: 代表Core命令の展開結果が手計算の期待と一致する。
L4(実行等価)は未実施(PowerPCの実行環境がない)。
割当て(PRO-30〜32): Core rnは枠の基底r30からの8*(n-1)。r0の読みは枠の-8、書きは捨て枠-16。
scratchはr11・r12・r3〜r6。予約はr1・r2・r13(memory_limit)・r30(枠)・r31(memory_base)・cr0。
"""

import unittest
from pathlib import Path

from assam.core_parser import CoreParser
from assam.translator import MappingExpander, TargetMappingLoader, TranslationCoverage, UnsupportedCoreInstruction
from assam.translator.expanded import FrameSlot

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
        self.assertEqual(sorted(report["unsupported"]), ["halt", "jal", "jr", "trap"])

    def test_l3_shift_masks_the_count_to_six_bits(self):
        self.assertEqual(expand("shl r3, r1, r2\n"), [
            ("ld_slot", ("r11", FrameSlot("r30", 0))),
            ("ld_slot", ("r12", FrameSlot("r30", 8))),
            ("rldicl", ("r12", "r12", 0, 58)),
            ("sld", ("r11", "r11", "r12")),
            ("std_slot", (FrameSlot("r30", 16), "r11")),
        ])

    def test_l3_divu_traps_on_zero_divisor(self):
        self.assertEqual(expand("divu r3, r1, r2\n"), [
            ("ld_slot", ("r11", FrameSlot("r30", 0))),
            ("ld_slot", ("r12", FrameSlot("r30", 8))),
            ("cmpdi", ("cr0", "r12", 0)),
            ("bne", ("cr0", "L0.nz")),
            ("assam_trap", (0,)),
            ("label", ("L0.nz",)),
            ("divdu", ("r11", "r11", "r12")),
            ("std_slot", (FrameSlot("r30", 16), "r11")),
        ])

    def test_l3_divs_handles_minus_one_divisor_without_relying_on_divd(self):
        # 除数-1はnegにする(MIN/-1=MIN)。0除数はtrap
        self.assertEqual(expand("divs r3, r1, r2\n"), [
            ("ld_slot", ("r11", FrameSlot("r30", 0))),
            ("ld_slot", ("r12", FrameSlot("r30", 8))),
            ("cmpdi", ("cr0", "r12", 0)),
            ("bne", ("cr0", "L0.nz")),
            ("assam_trap", (0,)),
            ("label", ("L0.nz",)),
            ("cmpdi", ("cr0", "r12", -1)),
            ("bne", ("cr0", "L0.ldiv")),
            ("neg", ("r11", "r11")),
            ("b", ("L0.ldone",)),
            ("label", ("L0.ldiv",)),
            ("divd", ("r11", "r11", "r12")),
            ("label", ("L0.ldone",)),
            ("std_slot", (FrameSlot("r30", 16), "r11")),
        ])

    def test_l3_branch_compares_into_cr0(self):
        self.assertEqual(expand("t:\nbrz r1, t\n"), [
            ("ld_slot", ("r11", FrameSlot("r30", 0))),
            ("cmpdi", ("cr0", "r11", 0)),
            ("beq", ("cr0", "t")),
        ])

    def test_r0_reads_the_zero_slot(self):
        # 枠方式ではr0の専用レジスタは無い。読みは枠の-8(ABIが0に初期化)
        self.assertEqual(expand("add r1, r0, r0\n")[0], ("ld_slot", ("r11", FrameSlot("r30", -8))))

    def test_unsupported_entries_are_explicit(self):
        with self.assertRaises(UnsupportedCoreInstruction):
            expand("const r1, 0\nhalt\n")


if __name__ == "__main__":
    unittest.main()
