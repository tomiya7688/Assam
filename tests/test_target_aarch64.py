"""AArch64(A64, LE)対応表v3(examples/targets/aarch64-a64-v1.mapping.json)のL1〜L3検査。

L1: loaderが受理。L2: 全Core v1命令が宣言されている。L3: 代表Core命令の展開が手計算の期待と一致する。
割当て: Core r1=x0, r2=x1, r3=x2。scratchはx16・x17。memory_limitはx28。L4は未実施。
"""

import unittest
from pathlib import Path

from assam.core_parser import CoreParser
from assam.translator import MappingExpander, TargetMappingLoader, TranslationCoverage, UnsupportedCoreInstruction

TABLE = Path(__file__).resolve().parents[1] / "examples/targets/aarch64-a64-v1.mapping.json"


def expand(text):
    mapping = TargetMappingLoader().load(TABLE)
    return [(i.opcode, i.operands) for i in MappingExpander(mapping).expand(CoreParser().parse(text))]


class Aarch64TableTest(unittest.TestCase):
    def test_l1_target_settings(self):
        mapping = TargetMappingLoader().load(TABLE)
        self.assertEqual(mapping.target["byte_order"], "little")
        self.assertEqual(mapping.target["branch_delay_slots"], 0)

    def test_l2_every_core_v1_mnemonic_is_declared(self):
        report = TranslationCoverage().report(TargetMappingLoader().load(TABLE))
        self.assertEqual(report["missing"], [])
        self.assertEqual(sorted(report["unsupported"]), ["halt", "jal", "jr", "trap"])

    def test_l3_signed_division_guards_zero_and_relies_on_sdiv(self):
        # 0除数はtrap。sdivのMIN/-1はMINを返す(Core仕様と一致。実機の確認はL4)
        self.assertEqual(expand("divs r3, r1, r2\n"), [
            ("cbnz", ("x1", "L0.nz")),
            ("assam_trap", (0,)),
            ("label", ("L0.nz",)),
            ("sdiv", ("x2", "x0", "x1")),
        ])

    def test_l3_remainder_uses_msub(self):
        # rem = a - q*b。msubはRd = Ra - Rn*Rm
        self.assertEqual(expand("remu r3, r1, r2\n")[-2:], [
            ("udiv", ("x16", "x0", "x1")),
            ("msub", ("x2", "x16", "x1", "x0")),
        ])

    def test_l3_seq_uses_clz(self):
        self.assertEqual(expand("seq r3, r1, r2\n"), [
            ("eor", ("x16", "x0", "x1")),
            ("clz", ("x2", "x16")),
            ("lsr", ("x2", "x2", 6)),
        ])

    def test_l3_branch_compares_then_conditional_branch(self):
        self.assertEqual(expand("t:\nbltu r1, r2, t\n"), [
            ("cmp", ("x0", "x1")),
            ("b.lo", ("t",)),
        ])

    def test_l3_signed_byte_load_with_bounds_and_limit_check(self):
        self.assertEqual(expand("ld8s r2, r1, 8\n"), [
            ("mov", ("x16", 8)),
            ("add", ("x16", "x0", "x16")),
            ("add", ("x17", "x16", 1)),
            ("cmp", ("x17", "x16")),
            ("b.lo", ("L0.oob",)),
            ("cmp", ("x28", "x17")),
            ("b.lo", ("L0.oob",)),
            ("ldrsb", ("x1", "x16", 0)),
            ("b", ("L0.done",)),
            ("label", ("L0.oob",)),
            ("assam_trap", (1,)),
            ("label", ("L0.done",)),
        ])

    def test_l3_set_on_less_uses_condition_operand(self):
        self.assertEqual(expand("slt r3, r1, r2\n"), [("cmp", ("x0", "x1")), ("cset", ("x2", "lt"))])
        self.assertEqual(expand("sltu r3, r1, r2\n"), [("cmp", ("x0", "x1")), ("cset", ("x2", "lo"))])

    def test_unsupported_entries_are_explicit(self):
        with self.assertRaises(UnsupportedCoreInstruction):
            expand("jr r1\n")


if __name__ == "__main__":
    unittest.main()
