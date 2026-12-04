"""ターゲット逆変換(WP-逆): 順変換の展開から戻し、往復で元に戻るか。戻せないものは理由つきで止まるか。"""

import unittest
from pathlib import Path

from assam.core_parser import CoreParser
from assam.translator import (
    MappingExpander,
    TargetLifter,
    TargetMappingLoader,
    UnliftableTargetInstruction,
)

ROOT = Path(__file__).resolve().parents[1] / "examples/targets"
RISCV = ROOT / "riscv64-rv64im-v1.mapping.json"
PPC = ROOT / "powerpc64-elfv2-v1.mapping.json"
ARM = ROOT / "aarch64-a64-v1.mapping.json"


def expansion(mapping, program):
    """Core Programを展開し、(ターゲット列, Coreラベル→ターゲット位置)を返す。"""
    expander = MappingExpander(mapping)
    names_at = {}
    for name, index in program.labels.items():
        names_at.setdefault(index, []).append(name)
    items, positions = [], {}
    for index, instruction in enumerate(program.instructions):
        for name in names_at.get(index, []):
            positions[name] = len(items)
        items.extend(expander.expand_instruction(instruction, index))
    return items, positions


def expanded_pairs(items):
    return [(item.opcode, item.operands) for item in items]


def round_trip(table, text):
    mapping = TargetMappingLoader().load(table)
    program = CoreParser().parse(text)
    items, positions = expansion(mapping, program)
    lifted = TargetLifter(mapping).lift(items, positions)
    return program, lifted


class RoundTripTest(unittest.TestCase):
    def assertSameProgram(self, original, lifted):
        self.assertEqual(
            [(i.opcode, i.operands) for i in lifted.instructions],
            [(i.opcode, i.operands) for i in original.instructions],
        )
        self.assertEqual(lifted.labels, original.labels)

    def test_riscv_round_trip_with_labels_and_helpers(self):
        # 同じ展開になる命令の組は、順変換では区別できない(単射ではない)。展開が一致することを検査する
        text = (
            "start:\nconst r1, 5\nconst r2, 4096\nxor r3, r1, r2\nbrz r3, start\n"
            "add r4, r0, r0\nhcall 7\nbrz r0, start\n"
        )
        mapping = TargetMappingLoader().load(RISCV)
        original, lifted = round_trip(RISCV, text)
        self.assertEqual(
            expanded_pairs(expansion(mapping, lifted)[0]),
            expanded_pairs(expansion(mapping, original)[0]),
        )
        self.assertEqual(lifted.labels, original.labels)

    def test_powerpc_round_trip_with_trap_and_local_labels(self):
        text = (
            "start:\nconst r1, 5\ndivs r3, r1, r2\ndivu r4, r1, r2\n"
            "brnz r1, start\nshl r3, r1, r2\nmul r3, r1, r2\nhcall 3\n"
        )
        original, lifted = round_trip(PPC, text)
        self.assertSameProgram(original, lifted)

    def test_aarch64_round_trip(self):
        original, lifted = round_trip(
            ARM,
            "divu r3, r1, r2\nxor r3, r1, r2\nshr r3, r1, r2\nbrz r1, t\nt:\nld16s r2, r1, 8\nst32 r2, r1, 4\n",
        )
        self.assertSameProgram(original, lifted)

    def test_memory_access_round_trips_on_both_targets(self):
        for table, text in (
            (RISCV, "ld32s r2, r1, 8\nst64 r2, r1, 16\n"),
            (PPC, "ld8s r2, r1, 8\nst16 r2, r1, 4\nld64 r3, r1, 100000\n"),
        ):
            with self.subTest(table=table.name):
                original, lifted = round_trip(table, text)
                self.assertSameProgram(original, lifted)

    def test_each_single_instruction_round_trips(self):
        mapping = TargetMappingLoader().load(PPC)
        for mnemonic in (
            "const r1, 1",
            "divu r3, r1, r2",
            "xor r3, r1, r2",
            "and r3, r1, r2",
            "shr r3, r1, r2",
        ):
            with self.subTest(instruction=mnemonic):
                original, lifted = round_trip(PPC, mnemonic + "\n")
                self.assertSameProgram(original, lifted)
        self.assertIsNotNone(mapping)


class UnliftableTest(unittest.TestCase):
    def test_foreign_target_instruction_is_reported(self):
        from assam.translator.expanded import ExpandedInstruction

        mapping = TargetMappingLoader().load(RISCV)
        items = [ExpandedInstruction("addi", ("x1", "x2", 7), 0)]
        with self.assertRaisesRegex(UnliftableTargetInstruction, "addi"):
            TargetLifter(mapping).lift(items, {})

    def test_altered_expansion_is_not_accepted(self):
        mapping = TargetMappingLoader().load(PPC)
        program = CoreParser().parse("divu r3, r1, r2\n")
        items, positions = expansion(mapping, program)
        # 比較の即値を1に変えた列は、どのCore命令の展開にもならない
        items[0] = type(items[0])("cmpdi", ("cr0", "r4", 1), 0)
        with self.assertRaises(UnliftableTargetInstruction):
            TargetLifter(mapping).lift(items, positions)

    def test_label_inside_a_window_is_rejected(self):
        mapping = TargetMappingLoader().load(PPC)
        program = CoreParser().parse("divu r3, r1, r2\n")
        items, _ = expansion(mapping, program)
        with self.assertRaisesRegex(
            UnliftableTargetInstruction, "inside a lifted window"
        ):
            TargetLifter(mapping).lift(items, {"mid": 2})


if __name__ == "__main__":
    unittest.main()
