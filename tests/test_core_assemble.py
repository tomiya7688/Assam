"""派生命令の展開(assemble)と、基底Core v1のラウンドトリップの検査。

派生命令の意味を、Pythonの64bit演算と突き合わせる。乱数はシードを固定する。
"""

import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from assam.core_parser import CoreParser  # noqa: E402
from assam.core_tools import (  # noqa: E402
    assemble_text,
    derived_table,
    format_text,
    run_assembled,
)
from assam.derived import derived_operand_kinds  # noqa: E402
from assam.instruction_set import InstructionSet  # noqa: E402
from l4_random import random_programs  # noqa: E402


def _signed64(value: int) -> int:
    # 64bitの値を符号つきに直す
    value &= (1 << 64) - 1
    return value - (1 << 64) if value >> 63 else value


class DerivedTableTest(unittest.TestCase):
    def test_table_matches_derived_operand_kinds(self):
        rows = derived_table()
        kinds = derived_operand_kinds()
        self.assertEqual([r["name"] for r in rows], sorted(kinds))
        for row in rows:
            self.assertEqual(row["operands"], kinds[row["name"]])

    def test_derived_names_are_not_basis_names(self):
        basis = set(InstructionSet().core_v1_definitions())
        for row in derived_table():
            self.assertNotIn(row["name"], basis)


class AssembleTest(unittest.TestCase):
    def test_assembled_text_uses_only_basis_instructions(self):
        source = "const r2, 5\nconst r3, 9\nsub r1, r2, r3\nhalt\n"
        text = assemble_text(source)
        basis = set(InstructionSet().core_v1_definitions())
        program = CoreParser().parse(text)  # 基底のみなら受理される
        for ins in program.instructions:
            self.assertIn(ins.opcode, basis)

    def test_assembled_text_is_canonical(self):
        source = "const r2, 5\nconst r3, 9\nsub r1, r2, r3\nhalt\n"
        text = assemble_text(source)
        self.assertEqual(format_text(text), text)


class DerivedSemanticsTest(unittest.TestCase):
    def test_sub_or_not_match_python_reference(self):
        rng = random.Random(20261206)
        for _ in range(120):
            a = rng.randrange(-(1 << 63), 1 << 63)
            b = rng.randrange(-(1 << 63), 1 << 63)
            source = (
                f"const r2, {a}\nconst r3, {b}\n"
                "sub r1, r2, r3\nor r4, r2, r3\nnot r5, r2\nhalt\n"
            )
            observation = run_assembled(source)
            regs = observation["registers"]
            self.assertEqual(observation["status"], "halted")
            self.assertEqual(_signed64(int(regs[1])), _signed64(a - b))
            self.assertEqual(_signed64(int(regs[4])), _signed64(a | b))
            self.assertEqual(_signed64(int(regs[5])), _signed64(~a))


class RoundTripTest(unittest.TestCase):
    def test_format_then_run_gives_the_same_observation(self):
        # 整形（正規形化）しても実行結果が変わらないことを、乱数プログラムで確かめる
        from assam.core_vm import CoreVM

        for name, text in random_programs(count=30).items():
            with self.subTest(program=name):
                original = CoreVM(CoreParser().parse(text), max_steps=5000).run()
                canonical = format_text(text)
                again = CoreVM(CoreParser().parse(canonical), max_steps=5000).run()
                self.assertEqual(original, again)


if __name__ == "__main__":
    unittest.main()
