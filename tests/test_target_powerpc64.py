"""PowerPC64 ELFv2(BE)の対応表(examples/targets/powerpc64-elfv2-v1.mapping.json、枠方式 schema v4)のL1〜L3検査。

L1: loaderが受理。L2: 全Core v1命令が宣言されている。L3: 代表Core命令の展開結果が手計算の期待と一致する。
L4(実行等価)は test_target_emulated.py の PowerPcSubsetTest で、命令の一部だけを解釈する小さなエミュレータにより検査する。
Coreメモリはlittleなので、2byte以上の guest 読み書きは反転命令(ldbrx・lhbrx など)を使う(PRO-34)。
割当て(PRO-30〜32): Core rnは枠の基底r30からの8*(n-1)。r0の読みは枠の-8、書きは捨て枠-16。
scratchはr11・r12・r3〜r6。予約はr1・r2・r13(memory_limit)・r30(枠)・r31(memory_base)・cr0。
"""

import unittest
from pathlib import Path

from assam.core_parser import CoreParser
from assam.translator import (
    MappingExpander,
    TargetMappingLoader,
    TranslationCoverage,
)
from assam.translator.expanded import FrameSlot

TABLE = (
    Path(__file__).resolve().parents[1]
    / "examples/targets/powerpc64-elfv2-v1.mapping.json"
)


def expand(text):
    mapping = TargetMappingLoader().load(TABLE)
    return [
        (i.opcode, i.operands)
        for i in MappingExpander(mapping).expand(CoreParser().parse(text))
    ]


class PowerPcTableTest(unittest.TestCase):
    def test_l1_target_settings(self):
        mapping = TargetMappingLoader().load(TABLE)
        self.assertEqual(mapping.target["byte_order"], "big")
        self.assertEqual(mapping.target["branch_delay_slots"], 0)

    def test_l2_every_core_v1_mnemonic_is_declared(self):
        report = TranslationCoverage().report(TargetMappingLoader().load(TABLE))
        self.assertEqual(report["missing"], [])
        self.assertEqual(report["unsupported"], {})

    def test_l3_signed_16bit_load_reverses_bytes_then_sign_extends(self):
        # 反転読みは符号を拡張しないので、lhbrxの後にextshを置く
        actual = expand("ld16s r3, r1, 0\n")
        self.assertEqual(
            actual[9:12],
            [
                ("lhbrx", ("r3", 0, "r11")),
                ("extsh", ("r3", "r3")),
                ("std_slot", (FrameSlot(base="r30", offset=16), "r3")),
            ],
        )

    def test_guest_memory_above_one_byte_never_uses_big_endian_plain_access(self):
        # Coreメモリはlittle。2byte以上の guest 読み書きに、BEのままのロード・ストアを残さない
        plain_big_endian = {"ld", "lwz", "lwa", "lhz", "lha", "std", "stw", "sth"}
        for text in (
            "ld64 r3, r1, 0\n",
            "ld32u r3, r1, 0\n",
            "ld32s r3, r1, 0\n",
            "ld16u r3, r1, 0\n",
            "ld16s r3, r1, 0\n",
            "st16 r1, r2, 0\n",
            "st32 r1, r2, 0\n",
            "st64 r1, r2, 0\n",
        ):
            with self.subTest(core=text.strip()):
                opcodes = {opcode for opcode, _ in expand(text)}
                self.assertEqual(opcodes & plain_big_endian, set())

    def test_l3_shift_masks_the_count_to_six_bits(self):
        self.assertEqual(
            expand("shl r3, r1, r2\n"),
            [
                ("ld_slot", ("r11", FrameSlot("r30", 0))),
                ("ld_slot", ("r12", FrameSlot("r30", 8))),
                ("rldicl", ("r12", "r12", 0, 58)),
                ("sld", ("r11", "r11", "r12")),
                ("std_slot", (FrameSlot("r30", 16), "r11")),
            ],
        )

    def test_l3_divu_traps_on_zero_divisor(self):
        self.assertEqual(
            expand("divu r3, r1, r2\n"),
            [
                ("ld_slot", ("r11", FrameSlot("r30", 0))),
                ("ld_slot", ("r12", FrameSlot("r30", 8))),
                ("cmpdi", ("cr0", "r12", 0)),
                ("bne", ("cr0", "L0.nz")),
                ("assam_trap", (0,)),
                ("label", ("L0.nz",)),
                ("divdu", ("r11", "r11", "r12")),
                ("std_slot", (FrameSlot("r30", 16), "r11")),
            ],
        )

    def test_l3_divs_handles_minus_one_divisor_without_relying_on_divd(self):
        # 除数-1はnegにする(MIN/-1=MIN)。0除数はtrap
        self.assertEqual(
            expand("divs r3, r1, r2\n"),
            [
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
            ],
        )

    def test_l3_branch_compares_into_cr0(self):
        self.assertEqual(
            expand("t:\nbrz r1, t\n"),
            [
                ("ld_slot", ("r11", FrameSlot("r30", 0))),
                ("cmpdi", ("cr0", "r11", 0)),
                ("beq", ("cr0", "t")),
            ],
        )

    def test_r0_reads_the_zero_slot(self):
        # 枠方式ではr0の専用レジスタは無い。読みは枠の-8(ABIが0に初期化)
        self.assertEqual(
            expand("add r1, r0, r0\n")[0], ("ld_slot", ("r11", FrameSlot("r30", -8)))
        )

    # {"責務": "jrが飛び石表の形(ld_slot・index_jump)に展開されることを確かめる(PRO-39)", "処理": ["jrを展開する", "命令名の列を確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_jr_expands_to_index_jump_through_a_scratch(self):
        self.assertEqual(
            [op for op, _ in expand("const r1, 0\njr r1\n")],
            ["li", "std_slot", "ld_slot", "assam_index_jump"],
        )


if __name__ == "__main__":
    unittest.main()
