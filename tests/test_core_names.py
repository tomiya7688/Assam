"""Core v1 のフルネーム表記（assam/core_names.py）の検査。

フルネームは表層の別名で、パーサーは正規名のProgramへ直すことを確かめる。
短い表記とフルネーム表記は、同じ意味のテキストで同じProgramになる。
"""

import unittest

from assam.core_syntax_error import CoreSyntaxError
from assam.core_emitter import CoreEmitter
from assam.core_names import FULL_NAMES, SHORT_NAMES, canonical_names_for
from assam.core_parser import CoreParser
from assam.instruction_set import InstructionSet

SHORT_TEXT = (
    "start:\n"
    "const r1, 5\n"
    "add r2, r1, r1\n"
    "xor r3, r1, r2\n"
    "ld8u r4, r1, 0\n"
    "st64 r2, r1, 8\n"
    "brz r3, start\n"
    "halt\n"
)
FULL_TEXT = (
    "start:\n"
    "constant r1, 5\n"
    "addition r2, r1, r1\n"
    "bitwise_xor r3, r1, r2\n"
    "load_unsigned_8 r4, r1, 0\n"
    "store_64 r2, r1, 8\n"
    "branch_if_zero r3, start\n"
    "halt\n"
)


def shape(program):
    # {"責務": "Programの命令とlabelを比べられる形にする", "処理": ["命令の(名前, operand)を並べる", "labelを辞書にする"], "引数": ["program: Program"], "戻り値": ["(命令の列, label)"], "副作用": [], "エラー": []}
    return (
        [(i.opcode, i.operands) for i in program.instructions],
        dict(program.labels),
    )


class FullNameTableTest(unittest.TestCase):
    # {"責務": "フルネーム表がCore v1の29命令と1対1であることを確かめる", "処理": ["正規名の集合を比べる", "フルネームの重複が無いことを確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_covers_exactly_the_core_v1_mnemonics(self):
        self.assertEqual(set(FULL_NAMES), set(InstructionSet().core_v1_definitions()))
        self.assertEqual(len(set(FULL_NAMES.values())), len(FULL_NAMES))
        self.assertEqual(len(SHORT_NAMES), len(FULL_NAMES))

    # {"責務": "未知の表記が拒否されることを確かめる", "処理": ["未知の表記で対応表を作る"], "引数": [], "戻り値": [], "副作用": [], "エラー": ["ValueError"]}
    def test_unknown_spelling_is_rejected(self):
        with self.assertRaises(ValueError):
            canonical_names_for("long")


class FullSpellingParserTest(unittest.TestCase):
    # {"責務": "フルネームのテキストが、短い表記と同じProgramになることを確かめる", "処理": ["両方を読む", "命令とlabelを比べる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_full_text_parses_to_the_same_program_as_short_text(self):
        short = CoreParser().parse(SHORT_TEXT)
        full = CoreParser(spelling="full").parse(FULL_TEXT)
        self.assertEqual(shape(full), shape(short))

    # {"責務": "フルネーム表記が短い名前を、短い表記が全角の名前を拒否することを確かめる", "処理": ["フルネームで短い名前を読む", "短い表記でフルネームを読む"], "引数": [], "戻り値": [], "副作用": [], "エラー": ["診断"]}
    def test_each_spelling_rejects_the_other(self):
        with self.assertRaises(CoreSyntaxError):
            CoreParser(spelling="full").parse("add r1, r2, r3\n")
        with self.assertRaises(CoreSyntaxError):
            CoreParser().parse("addition r1, r2, r3\n")

    # {"責務": "派生命令と全角表記の併用が拒否されることを確かめる", "処理": ["derivedとfullを同時に指定する"], "引数": [], "戻り値": [], "副作用": [], "エラー": ["ValueError"]}
    def test_full_spelling_cannot_combine_with_derived_names(self):
        with self.assertRaises(ValueError):
            CoreParser(derived=True, spelling="full")


class FullSpellingEmitterTest(unittest.TestCase):
    # {"責務": "フルネーム表記で出力したテキストを読み直すと、同じProgramになることを確かめる", "処理": ["短い表記を読む", "フルネームで出力する", "読み直して比べる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_full_output_round_trips(self):
        program = CoreParser().parse(SHORT_TEXT)
        text = CoreEmitter(spelling="full").emit(program)
        self.assertIn("addition r2, r1, r1", text)
        self.assertNotIn("add r2", text)
        self.assertEqual(shape(CoreParser(spelling="full").parse(text)), shape(program))

    # {"責務": "既定の出力が従来の正規名のままであることを確かめる", "処理": ["既定で出力する", "正規名が含まれ、全角が無いことを確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_default_output_keeps_short_names(self):
        program = CoreParser().parse(SHORT_TEXT)
        text = CoreEmitter().emit(program)
        self.assertIn("add r2, r1, r1", text)
        self.assertNotIn("addition", text)


if __name__ == "__main__":
    unittest.main()
