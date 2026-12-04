"""x86-64 (System V) の対応表 schema v4（枠方式）のL1〜L3検査(WP-C2)。実行の意味はL4で未検証。"""

import unittest
from pathlib import Path

from assam.core_parser import CoreParser
from assam.translator import MappingExpander, TargetLifter, TargetMappingLoader
from assam.translator.expanded import FrameSlot

TABLE = (
    Path(__file__).resolve().parents[1]
    / "examples"
    / "targets"
    / "x86-64-sysv-v1.mapping.json"
)
IN_SCOPE_COUNT = 29
UNSUPPORTED = set()


class X86FrameTableTest(unittest.TestCase):
    # {"責務": "表を読み込み、L1(受理)とL2(29命令の宣言)を検査する", "処理": ["loaderで読む", "命令ごとのvariantを集計", "未対応の4命令と、残りのin-scope数を確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    @classmethod
    def setUpClass(cls):
        cls.mapping = TargetMappingLoader().load(TABLE)

    def test_declares_all_29_basis_instructions(self):
        self.assertEqual(len(self.mapping.variants), 29)
        unsupported = {
            name for name, vs in self.mapping.variants.items() if "unsupported" in vs[0]
        }
        self.assertEqual(unsupported, UNSUPPORTED)
        self.assertEqual(len(self.mapping.variants) - len(unsupported), IN_SCOPE_COUNT)

    # {"責務": "add r3, r1, r2 の展開がscratchと枠の番地だけを使うことを検査する(L3)", "処理": ["展開する", "命令列と枠の番地を確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_add_expands_through_frame_slots(self):
        items = MappingExpander(self.mapping).expand(
            CoreParser().parse("add r3, r1, r2\n")
        )
        self.assertEqual(
            [i.opcode for i in items], ["mov_r64_slot", "add_r64_slot", "mov_slot_r64"]
        )
        self.assertEqual(items[0].operands, ("r10", FrameSlot("rbp", 0)))
        self.assertEqual(items[1].operands, ("r10", FrameSlot("rbp", 8)))
        self.assertEqual(items[2].operands, (FrameSlot("rbp", 16), "r10"))

    # {"責務": "r0の読みは0の固定スロット(rbp-8)を比べることを検査する(Q20)", "処理": ["brz r0 を展開", "比較の番地を確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_brz_on_r0_reads_zero_slot(self):
        items = MappingExpander(self.mapping).expand(
            CoreParser().parse("brz r0, t\nconst r1, 0\nt:\nconst r2, 1\n")
        )
        self.assertEqual(items[0].opcode, "cmp_slot_imm8")
        self.assertEqual(items[0].operands, (FrameSlot("rbp", -8), 0))

    # {"責務": "代表的な直線の命令列が、展開して逆変換すると元に戻ることを検査する(L3)", "処理": ["代表命令を展開", "逆変換", "Core命令列が一致することを確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_halt_and_explicit_trap_expand_to_exit_items(self):
        # haltは停止の入口へ、trapは明示のコード(上位へ入る)つきで入口へ(PRO-37)
        expanded = [
            (item.opcode, item.operands)
            for item in MappingExpander(self.mapping).expand(
                CoreParser().parse("halt\ntrap 7\n")
            )
        ]
        self.assertEqual(expanded, [("assam_halt", ()), ("assam_trap", (4, 7))])

    def test_straight_line_program_round_trips(self):
        text = (
            "\n".join(
                [
                    "const r1, 7",
                    "add r2, r1, r1",
                    "mul r3, r1, r2",
                    "mulhu r4, r1, r2",
                    "divu r5, r3, r1",
                    "divs r6, r3, r1",
                    "shl r7, r1, r2",
                    "shr r8, r3, r1",
                    "and r9, r1, r2",
                    "xor r10, r1, r2",
                    "ld8u r11, r1, 4",
                    "ld64 r12, r1, 8",
                    "st64 r2, r1, 16",
                    "st8 r2, r1, 1",
                    "hcall 3",
                ]
            )
            + "\n"
        )
        program = CoreParser().parse(text)
        items = MappingExpander(self.mapping).expand(program)
        lifted = TargetLifter(self.mapping).lift(items, {})
        self.assertEqual(
            [(i.opcode, i.operands) for i in lifted.instructions],
            [(i.opcode, i.operands) for i in program.instructions],
        )

    # {"責務": "jalのリンク値が次命令のindexになることを、展開で確かめる(PRO-41)", "処理": ["jal r2, f を含む表で展開する", "書き込む即値が次のindex(1)であることを確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_jal_link_value_is_the_next_index(self):
        items = MappingExpander(self.mapping).expand(
            CoreParser().parse("jal r2, f\nf:\nhalt\n")
        )
        self.assertEqual(items[0].opcode, "mov_r64_imm64")
        self.assertEqual(items[0].operands[1], 1)


if __name__ == "__main__":
    unittest.main()
