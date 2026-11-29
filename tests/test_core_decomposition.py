"""PRO-27: 残りのCore命令の組合せで書ける命令はCoreに置かない。分解がその意味と一致するかをVMで検査する。

削除した命令は、Core parserが受け付けないので、元の意味を仕様(Python式)として書き、分解のVM結果と比べる。
結果はr3、入力はr1・r2。分岐は「取る→r3=1、取らない→r3=0」。
"""

import random
import unittest

from assam.core_parser import CoreParser
from assam.core_vm import CoreVM
from assam.instruction_set import InstructionSet

M = 2**64
MASK = M - 1


def signed(value):
    return value - M if value >= 2**63 else value


# 削除した命令の意味(仕様)。非分岐は結果、分岐は「分岐するか」
SPEC = {
    "mov": lambda a, b: a,
    "not": lambda a, b: (~a) & MASK,
    "sub": lambda a, b: (a - b) & MASK,
    "seq": lambda a, b: int(a == b),
    "or": lambda a, b: a | b,
}
BRANCH_SPEC = {
    "brz": lambda a, b: a == 0,
    "brnz": lambda a, b: a != 0,
    "jump": lambda a, b: True,
    "blt": lambda a, b: signed(a) < signed(b),
    "bltu": lambda a, b: a < b,
    "bge": lambda a, b: signed(a) >= signed(b),
    "bgeu": lambda a, b: a >= b,
}

# 分解(残りのCore命令だけ、3命令以内)
DECOMPOSITIONS = {
    "mov": "add r3, r1, r0",
    "not": "const r4, -1\nxor r3, r1, r4",
    "sub": "const r4, -1\nmul r5, r2, r4\nadd r3, r1, r5",
    "seq": "xor r5, r1, r2\nconst r6, 1\nsltu r3, r5, r6",
    "or": "xor r5, r1, r2\nand r6, r1, r2\nadd r3, r5, r6",
    "brz": "beq r1, r0, y",
    "brnz": "bne r1, r0, y",
    "jump": "beq r0, r0, y",
    "blt": "slt r5, r1, r2\nbne r5, r0, y",
    "bltu": "sltu r5, r1, r2\nbne r5, r0, y",
    "bge": "slt r5, r1, r2\nbeq r5, r0, y",
    "bgeu": "sltu r5, r1, r2\nbeq r5, r0, y",
}


def branch_program(body):
    """body の分岐先 y に入ったら r3=1、入らなければ r3=0。"""
    return f"const r3, 0\n{body}\nhalt\ny:\nconst r3, 1\nhalt\n"


def run(text, a, b):
    vm = CoreVM(CoreParser().parse(text), max_steps=200)
    vm.registers[1], vm.registers[2] = a, b
    obs = vm.run()
    return obs["status"], obs["registers"][3], obs.get("trap")


def sample_values():
    rnd = random.Random(7)
    edge = [0, 1, 2, 3, M - 1, M - 2, 2**63, 2**63 - 1, 2**63 + 1]
    return edge + [rnd.randrange(M) for _ in range(60)]


class DecompositionTest(unittest.TestCase):
    def test_removed_instructions_are_not_core_v1(self):
        names = set(InstructionSet().core_v1_definitions())
        self.assertEqual(names & set(DECOMPOSITIONS), set())
        self.assertEqual(len(names), 34)

    def test_non_branch_decompositions_match_the_spec(self):
        values = sample_values()
        for name, decomposed in DECOMPOSITIONS.items():
            if name not in SPEC:
                continue
            with self.subTest(instruction=name):
                text = f"{decomposed}\nhalt\n"
                for a in values:
                    for b in values[:25]:
                        status, result, trap = run(text, a, b)
                        self.assertEqual(status, "halted")
                        self.assertEqual(int(result), SPEC[name](a, b), (name, a, b))

    def test_branch_decompositions_take_the_same_path_as_the_spec(self):
        values = sample_values()
        for name, decomposed in DECOMPOSITIONS.items():
            if name not in BRANCH_SPEC:
                continue
            with self.subTest(instruction=name):
                text = branch_program(decomposed)
                for a in values:
                    for b in values[:25]:
                        status, result, trap = run(text, a, b)
                        self.assertEqual(status, "halted")
                        self.assertEqual(result == "1", BRANCH_SPEC[name](a, b), (name, a, b))

    def test_decompositions_use_only_core_v1_and_at_most_three_instructions(self):
        names = set(InstructionSet().core_v1_definitions())
        for name, decomposed in DECOMPOSITIONS.items():
            used = {line.split()[0] for line in decomposed.splitlines()}
            with self.subTest(instruction=name):
                self.assertLessEqual(used, names)
                self.assertLessEqual(len(decomposed.splitlines()), 3)


if __name__ == "__main__":
    unittest.main()
