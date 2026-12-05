"""AArch64(A64, LE)対応表v3(examples/targets/aarch64-a64-v1.mapping.json)のL1〜L3検査。

L1: loaderが受理。L2: 全Core v1命令が宣言されている。L3: 代表Core命令の展開が手計算の期待と一致する。
割当て(枠方式、schema v4・PRO-30〜32): Core rnは枠の基底x27からの8*(n-1)。scratchはx16・x17・x0〜x3。予約はx26(memory_base)・x27(枠)・x28(memory_limit)。L4は未実施。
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
    Path(__file__).resolve().parents[1] / "examples/targets/aarch64-a64-v1.mapping.json"
)


def expand(text):
    mapping = TargetMappingLoader().load(TABLE)
    return [
        (i.opcode, i.operands)
        for i in MappingExpander(mapping).expand(CoreParser().parse(text))
    ]


class Aarch64TableTest(unittest.TestCase):
    def test_l1_target_settings(self):
        mapping = TargetMappingLoader().load(TABLE)
        self.assertEqual(mapping.target["byte_order"], "little")
        self.assertEqual(mapping.target["branch_delay_slots"], 0)

    def test_l2_every_core_v1_mnemonic_is_declared(self):
        report = TranslationCoverage().report(TargetMappingLoader().load(TABLE))
        self.assertEqual(report["missing"], [])
        self.assertEqual(report["unsupported"], {})

    def test_l3_signed_division_guards_zero_and_relies_on_sdiv(self):
        # 0除数はtrap。sdivのMIN/-1はMINを返す(Core仕様と一致。実機の確認はL4)
        self.assertEqual(
            expand("divs r3, r1, r2\n"),
            [
                ("ldr_slot", ("x16", FrameSlot("x27", 0))),
                ("ldr_slot", ("x17", FrameSlot("x27", 8))),
                ("cbnz", ("x17", "L0.nz")),
                ("assam_trap", (0,)),
                ("label", ("L0.nz",)),
                ("sdiv", ("x16", "x16", "x17")),
                ("str_slot", (FrameSlot("x27", 16), "x16")),
            ],
        )

    def test_l3_branch_compares_then_conditional_branch(self):
        self.assertEqual(
            expand("t:\nbrz r1, t\n"),
            [
                ("ldr_slot", ("x16", FrameSlot("x27", 0))),
                ("cbz", ("x16", "t")),
            ],
        )

    def test_l3_signed_byte_load_with_bounds_and_limit_check(self):
        self.assertEqual(
            expand("ld8s r2, r1, 8\n"),
            [
                ("ldr_slot", ("x16", FrameSlot("x27", 0))),
                ("mov_imm64", ("x17", 8)),
                ("add", ("x16", "x16", "x17")),
                ("add", ("x17", "x16", 1)),
                ("cmp", ("x17", "x16")),
                ("b.lo", ("L0.oob",)),
                ("cmp", ("x28", "x17")),
                ("b.lo", ("L0.oob",)),
                ("add", ("x16", "x16", "x26")),
                ("ldrsb", ("x0", "x16", 0)),
                ("str_slot", (FrameSlot("x27", 8), "x0")),
                ("b", ("L0.done",)),
                ("label", ("L0.oob",)),
                ("assam_trap", (1,)),
                ("label", ("L0.done",)),
            ],
        )

    # {"責務": "jrが飛び石表の形(ldr_slot・index_jump)に展開されることを確かめる(PRO-39)", "処理": ["jr r1を展開する", "命令名の列を確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_jr_expands_to_index_jump_through_a_scratch(self):
        items = expand("jr r1\n")
        self.assertEqual(
            [opcode for opcode, _ in items], ["ldr_slot", "assam_index_jump"]
        )


if __name__ == "__main__":
    unittest.main()
