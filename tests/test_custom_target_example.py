"""独自ターゲットの最小例(examples/targets/custom-fpga-mini-v1.mapping.json)の検査(C5)。

表の書き方の見本として、読込み・網羅・展開・明示の診断が動くことを確かめる。
"""

import unittest
from pathlib import Path

from assam.core_parser import CoreParser
from assam.translator import MappingExpander, TargetMappingLoader, TranslationCoverage
from assam.translator.translation_error import TranslationError
from assam.translator.unsupported_error import UnsupportedCoreInstruction

TABLE = (
    Path(__file__).resolve().parents[1]
    / "examples/targets/custom-fpga-mini-v1.mapping.json"
)


def expand(text):
    mapping = TargetMappingLoader().load(TABLE)
    return [
        (item.opcode, item.operands)
        for item in MappingExpander(mapping).expand(CoreParser().parse(text))
    ]


class CustomTargetExampleTest(unittest.TestCase):
    def test_every_core_v1_mnemonic_is_declared(self):
        report = TranslationCoverage().report(TargetMappingLoader().load(TABLE))
        self.assertEqual(report["missing"], [])
        self.assertEqual(sorted(report["in_scope"]), ["add", "and", "const", "xor"])

    def test_in_scope_instructions_expand_to_the_declared_sequences(self):
        self.assertEqual(expand("add r1, r2, r3\n"), [("soft.add", ("a0", "a1", "a2"))])
        self.assertEqual(expand("const r2, 7\n"), [("soft.li", ("a1", 7))])

    def test_an_unmapped_core_register_is_an_explicit_error(self):
        with self.assertRaisesRegex(TranslationError, "r4 is not mapped"):
            expand("add r4, r1, r2\n")

    def test_an_unsupported_core_instruction_names_its_reason(self):
        with self.assertRaisesRegex(
            UnsupportedCoreInstruction, "minimal custom target"
        ):
            expand("mul r1, r2, r3\n")


if __name__ == "__main__":
    unittest.main()
