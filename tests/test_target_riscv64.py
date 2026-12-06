"""RISC-V RV64IM 対応表(examples/targets/riscv64-rv64im-v1.mapping.json、枠方式 schema v4)のL1〜L3検査。

割当て(PRO-30〜32): Core rnは枠の基底x8からの8*(n-1)。r0の読みは枠の-8、書きは捨て枠-16。
scratchはx5・x6・x7・x10〜x12。予約はx2・x3(memory_limit)・x4・x8(枠)・x9(memory_base)。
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
)
from assam.translator.expanded import FrameSlot
from assam.translator.trap_ids import TRAP_IDS

TABLE = (
    Path(__file__).resolve().parents[1]
    / "examples/targets/riscv64-rv64im-v1.mapping.json"
)


def expand(text):
    mapping = TargetMappingLoader().load(TABLE)
    return [
        (i.opcode, i.operands)
        for i in MappingExpander(mapping).expand(CoreParser().parse(text))
    ]


class RiscvTableTest(unittest.TestCase):
    def test_l1_loader_accepts_table(self):
        mapping = TargetMappingLoader().load(TABLE)
        self.assertEqual(mapping.target["architecture"], "riscv64")
        self.assertEqual(mapping.target["byte_order"], "little")

    def test_l2_every_core_v1_mnemonic_is_declared(self):
        report = TranslationCoverage().report(TargetMappingLoader().load(TABLE))
        self.assertEqual(report["missing"], [])
        self.assertEqual(len(report["in_scope"]) + len(report["unsupported"]), 29)
        self.assertEqual(report["unsupported"], {})

    def test_l3_golden_program(self):
        text = (
            "start:\n"
            "const r1, 5\n"
            "const r2, 4096\n"
            "xor r3, r1, r2\n"
            "brz r3, start\n"
            "add r4, r0, r0\n"
            "hcall 7\n"
            "brz r0, start\n"
        )
        self.assertEqual(
            expand(text),
            [
                ("li", ("x5", 5)),
                ("sd_slot", (FrameSlot("x8", 0), "x5")),
                ("li", ("x5", 4096)),
                ("sd_slot", (FrameSlot("x8", 8), "x5")),
                ("ld_slot", ("x5", FrameSlot("x8", 0))),
                ("ld_slot", ("x6", FrameSlot("x8", 8))),
                ("xor", ("x5", "x5", "x6")),
                ("sd_slot", (FrameSlot("x8", 16), "x5")),
                ("ld_slot", ("x5", FrameSlot("x8", 16))),
                ("beq", ("x5", "x0", "start")),
                ("ld_slot", ("x5", FrameSlot("x8", -8))),
                ("ld_slot", ("x6", FrameSlot("x8", -8))),
                ("add", ("x5", "x5", "x6")),
                ("sd_slot", (FrameSlot("x8", 24), "x5")),
                ("assam_trap", (TRAP_IDS["unknown_helper"], 7)),
                ("ld_slot", ("x5", FrameSlot("x8", -8))),
                ("beq", ("x5", "x0", "start")),
            ],
        )

    def test_division_guards_zero_then_uses_div(self):
        # RISC-Vは0除数で-1を返しtrapしないので、表で前置の検査を宣言する。MIN/-1はMINを返す(Coreと一致)
        self.assertEqual(
            expand("divs r2, r1, r3\n"),
            [
                ("ld_slot", ("x5", FrameSlot("x8", 0))),
                ("ld_slot", ("x6", FrameSlot("x8", 16))),
                ("bne", ("x6", "x0", "L0.nz")),
                ("assam_trap", (0,)),
                ("label", ("L0.nz",)),
                ("div", ("x5", "x5", "x6")),
                ("sd_slot", (FrameSlot("x8", 8), "x5")),
            ],
        )

    # {"責務": "jalとjrが飛び石表の形に展開されることを確かめる(PRO-39)", "処理": ["jalとjrを展開する", "命令名の列を確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_jal_and_jr_expand_through_the_stub_form(self):
        self.assertEqual(
            [op for op, _ in expand("jal r2, f\nf:\nhalt\n")],
            ["li", "sd_slot", "j", "assam_halt"],
        )
        self.assertEqual(
            [op for op, _ in expand("jr r1\n")], ["ld_slot", "assam_index_jump"]
        )

    def test_load_checks_wrap_and_memory_limit_before_access(self):
        # ea=base+off、end=ea+w。end<eaなら折返し、memory_limit<endなら範囲外。どちらもアクセス前にtrap
        self.assertEqual(
            expand("ld32s r2, r1, 8\n"),
            [
                ("ld_slot", ("x5", FrameSlot("x8", 0))),
                ("li", ("x6", 8)),
                ("add", ("x5", "x5", "x6")),
                ("addi", ("x6", "x5", 4)),
                ("bltu", ("x6", "x5", "L0.oob")),
                ("bltu", ("x3", "x6", "L0.oob")),
                ("add", ("x5", "x5", "x9")),
                ("lw", ("x7", "x5", 0)),
                ("sd_slot", (FrameSlot("x8", 8), "x7")),
                ("j", ("L0.done",)),
                ("label", ("L0.oob",)),
                ("assam_trap", (1,)),
                ("label", ("L0.done",)),
            ],
        )

    def test_registers_beyond_the_frame_are_still_addressed(self):
        # 枠方式では表にレジスタ番号の上限が無い(r27は枠の208番地)
        self.assertEqual(
            expand("const r27, 1\n"),
            [
                ("li", ("x5", 1)),
                ("sd_slot", (FrameSlot("x8", 208), "x5")),
            ],
        )


if __name__ == "__main__":
    unittest.main()
