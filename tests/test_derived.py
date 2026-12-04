"""派生命令(PRO-28)の展開を仕様と照合する。展開後は基底だけで、Core検査を通ること。

入力 r1=a、r2=b。結果 r3。分岐は「取る→r3=1、取らない→r3=0」の形で検査する。
"""

import random
import unittest

from assam.core_program_check import CoreProgramValidator
from assam.core_vm import CoreVM
from assam.derived import derived_operand_kinds, lower_program
from assam.instruction_set import InstructionSet
from assam.ir import Immediate, Instruction, Program, Register, Symbol

M = 2**64
MIN = 2**63


def s(x):
    return x - M if x >= MIN else x


def values():
    rnd = random.Random(11)
    edge = [0, 1, 2, 3, 63, 64, M - 1, M - 2, MIN, MIN - 1, MIN + 1, MIN - 63, MIN + 63]
    return edge + [rnd.randrange(M) for _ in range(60)]


def run_value(instructions, a, b, labels=None):
    program = Program(instructions, labels or {}, None)
    lowered = lower_program(program)
    CoreProgramValidator().check(lowered)
    vm = CoreVM(lowered, max_steps=5000)
    vm.registers[1], vm.registers[2] = a, b
    observed = vm.run()
    return observed["status"], int(observed["registers"][3])


SPEC = {
    "sub": lambda a, b: (a - b) % M,
    "or": lambda a, b: a | b,
    "not": lambda a, b: (~a) % M,
    "mov": lambda a, b: a,
    "sar": lambda a, b: (s(a) >> (b & 63)) % M,
    "seq": lambda a, b: int(a == b),
    "slt": lambda a, b: int(s(a) < s(b)),
    "sltu": lambda a, b: int(a < b),
    "remu": lambda a, b: a % b,
    "rems": lambda a, b: (s(a) - int(_div_toward_zero(s(a), s(b))) * s(b)) % M,
}


def _div_toward_zero(a, b):
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


class DerivedTest(unittest.TestCase):
    def test_not_in_core_and_listed_as_derived(self):
        core = set(InstructionSet().core_v1_definitions())
        self.assertEqual(len(core), 29)
        self.assertEqual(core & set(derived_operand_kinds()), set())

    def test_value_derivations_match_the_spec(self):
        vals = values()
        for name, spec in SPEC.items():
            kinds = derived_operand_kinds()[name]
            with self.subTest(instruction=name):
                instruction = Instruction(
                    name,
                    (Register(3), Register(1), Register(2))
                    if len(kinds) == 3
                    else (Register(3), Register(1)),
                )
                for a in vals:
                    for b in vals[:20]:
                        if name in ("remu", "rems") and b == 0:
                            continue
                        status, result = run_value(
                            [instruction, Instruction("halt", ())], a, b
                        )
                        self.assertEqual(status, "halted")
                        self.assertEqual(result, spec(a, b), (name, a, b))

    def test_branch_derivations_take_the_same_path_as_the_spec(self):
        vals = values()
        cases = {
            "beq": lambda a, b: a == b,
            "bne": lambda a, b: a != b,
            "blt": lambda a, b: s(a) < s(b),
            "bge": lambda a, b: s(a) >= s(b),
            "bltu": lambda a, b: a < b,
            "bgeu": lambda a, b: a >= b,
        }
        for name, taken in cases.items():
            with self.subTest(instruction=name):
                body = [
                    Instruction("const", (Register(3), Immediate(0))),
                    Instruction(name, (Register(1), Register(2), Symbol("y"))),
                    Instruction("halt", ()),
                    Instruction("const", (Register(3), Immediate(1))),
                    Instruction("halt", ()),
                ]
                labels = {"y": 3}
                for a in vals:
                    for b in vals[:20]:
                        status, result = run_value(body, a, b, labels)
                        self.assertEqual(status, "halted")
                        self.assertEqual(result == 1, taken(a, b), (name, a, b))

    def test_jump_is_a_branch_on_r0(self):
        body = [
            Instruction("const", (Register(3), Immediate(0))),
            Instruction("jump", (Symbol("y"),)),
            Instruction("halt", ()),
            Instruction("const", (Register(3), Immediate(1))),
            Instruction("halt", ()),
        ]
        status, result = run_value(body, 5, 5, {"y": 3})
        self.assertEqual((status, result), ("halted", 1))


if __name__ == "__main__":
    unittest.main()
