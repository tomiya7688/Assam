"""profile別のoperand許可の検査（Issue #10）。

full ASSAMとCore v1で許可されるoperand（register・即値・symbol）を確かめ、
Core v1だけが string literal を拒否することと、Core v1の命令表に
文字列処理の高級命令が無いことを確かめる。
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from assam.core_parser import CoreParser
from assam.core_program_check import CoreProgramValidator
from assam.core_syntax_error import CoreSyntaxError
from assam.instruction_set import InstructionSet
from assam.parser import parse_program

# register・即値・symbol（分岐先label）だけを使うテキスト。それぞれの profile の命令名で書く。
# full ASSAM は full 名（move・jump）、Core v1 は短い名（const・brz）を使う。
FULL_COMMON_TEXT = "start:\nmove r1, 5\nadd r2, r1, r1\njump start\nhalt\n"
CORE_COMMON_TEXT = "start:\nconst r1, 5\nadd r2, r1, r1\nbrz r2, start\nhalt\n"

# string literal をoperandに持つテキスト。Full では許可されるが Core v1 では拒否されるべき。
STRING_TEXT = 'start:\nconst r1, "abc"\nhalt\n'

# 文字列処理として想定される高級命令名（Core v1の命令表に含まれてはならない）。
STRING_OP_NAMES = {
    "strlen",
    "strcmp",
    "strcpy",
    "strcat",
    "strchr",
    "memcpy",
    "memcmp",
    "substr",
    "concat",
    "string",
    "text",
}


class ProfileOperandTest(unittest.TestCase):
    # {
    #   "責務": {"test_core_v1_rejects_string_literal_operand": "Core v1 が string literal の operand を拒否することを確かめる"},
    #   "処理": ["STRING_TEXT を CoreParser で parse する", "CoreSyntaxError が出ることを確かめる", "例外メッセージに core.profile.disallowed が含まれることを確かめる"],
    #   "エラー": {"CoreSyntaxError": "string literal の operand を Core v1 が拒否したとき期待される例外"},
    #   "補足": ["副作用は無く、引数・戻り値も無い"]
    # }
    def test_core_v1_rejects_string_literal_operand(self):
        # (a) Core v1 では string literal の operand が CoreSyntaxError で拒否される。
        with self.assertRaises(CoreSyntaxError) as ctx:
            CoreParser().parse(STRING_TEXT)
        self.assertIn("core.profile.disallowed", str(ctx.exception))

    # {
    #   "責務": {"test_full_accepts_string_literal_operand_that_core_rejects": "full ASSAM が同じ string literal の operand を受理することを確かめる（Core だけが拒否する対比）"},
    #   "処理": ["STRING_TEXT を parse_program で parse する", "profile が None であることを確かめる", "命令数が 2 であることを確かめる"],
    #   "補足": ["副作用は無く、引数・戻り値も無い"]
    # }
    def test_full_accepts_string_literal_operand_that_core_rejects(self):
        # (a') 同じテキストは full ASSAM の parse では受理される（Core だけが拒否する対比）。
        program = parse_program(STRING_TEXT)
        self.assertIsNone(program.profile)
        self.assertEqual(len(program.instructions), 2)

    # {
    #   "責務": {"test_register_immediate_symbol_operands_pass_in_both_profiles": "register・即値・symbol の operand が full と Core v1 の両方で検査を通ることを確かめる"},
    #   "処理": ["FULL_COMMON_TEXT を parse して InstructionSet で validate する", "CORE_COMMON_TEXT を CoreParser で parse して CoreProgramValidator で check する"],
    #   "エラー": {"検査例外": "どちらかの profile で検査が失敗した場合、テストが失敗する"},
    #   "補足": ["副作用は無く、引数・戻り値も無い"]
    # }
    def test_register_immediate_symbol_operands_pass_in_both_profiles(self):
        # (b) register・即値・symbol の operand は full と Core v1 の両方で通る。
        full_program = parse_program(FULL_COMMON_TEXT)
        InstructionSet().validate(full_program)

        core_program = CoreParser().parse(CORE_COMMON_TEXT)
        CoreProgramValidator().check(core_program)

    # {
    #   "責務": {"test_core_v1_command_table_has_no_string_operations": "Core v1 の命令表に文字列系の高級命令が無いことを確かめる"},
    #   "処理": ["InstructionSet の core_v1_definitions から可用な命令名を集める", "STRING_OP_NAMES との積集合が空であることを確かめる", "各命令名が str で始まらないことを確かめる"],
    #   "補足": ["副作用は無く、引数・戻り値も無い"]
    # }
    def test_core_v1_command_table_has_no_string_operations(self):
        # (c) Core v1 の命令表（可用エントリ）に文字列系の高級命令が無い。
        core_names = set(InstructionSet().core_v1_definitions())
        self.assertFalse(
            core_names & STRING_OP_NAMES,
            f"Core v1 has string-level instructions: {sorted(core_names & STRING_OP_NAMES)}",
        )
        for name in core_names:
            self.assertFalse(
                name.startswith("str"),
                f"Core v1 instruction name looks like a string operation: {name!r}",
            )


if __name__ == "__main__":
    unittest.main()
