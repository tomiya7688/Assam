"""ランタイムhelper呼出しの下ろし(assam/translator/helper_abi.py)の形を、実行なしで確かめる。

実行の一致はL4(test_target_emulated.py・test_target_x86_64_native.py)が確かめる。
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from l4_programs import (  # noqa: E402
    ADD_CARRY,
    HELPER_EXPECTED_CALLS,
    HELPER_PROGRAMS,
    HELPER_SET,
    MEMORY_BYTES,
    helper_set_for,
)

from assam.core_parser import CoreParser  # noqa: E402
from assam.core_vm import CoreVM  # noqa: E402
from assam.translator import MappingExpander, TargetMappingLoader  # noqa: E402
from assam.translator.helper_abi import (  # noqa: E402
    expand_with_helpers,
    lower_helper_call,
)

TARGETS = Path(__file__).resolve().parents[1] / "examples" / "targets"
TABLES = {
    "x86": "x86-64-sysv-v1.mapping.json",
    "arm64": "aarch64-a64-v1.mapping.json",
    "riscv": "riscv64-rv64im-v1.mapping.json",
    "ppc": "powerpc64-elfv2-v1.mapping.json",
}
# 設計§8: 引数レジスタ、結果レジスタ
EXPECTED = {
    "x86": (["rdi", "rsi", "rdx", "rcx", "r8", "r9"], ["rax", "rdx"]),
    "arm64": ([f"x{n}" for n in range(6)], ["x0", "x1"]),
    "riscv": ([f"x{n}" for n in range(10, 16)], ["x10", "x11"]),
}


class HelperAbiTest(unittest.TestCase):
    # {"責務": "ISAごとに、枠→引数レジスタ(r1〜r6)・呼出し・結果(r1,r2)→枠の順の項目になることを確かめる", "処理": ["引数のレジスタと枠の位置を照合", "呼出しが結果の書込みより前にあることを確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_lowering_order_per_isa(self):
        for key, (arguments, results) in EXPECTED.items():
            with self.subTest(isa=key):
                mapping = TargetMappingLoader().load(TARGETS / TABLES[key])
                items = lower_helper_call(
                    mapping.target, mapping.resources.frame_slot, ADD_CARRY, 3, 10
                )
                self.assertEqual(len(items), 6 + 1 + 2)
                loads, call, stores = items[:6], items[6], items[7:]
                self.assertEqual([i.operands[0] for i in loads], arguments)
                self.assertEqual(
                    [i.operands[1].offset for i in loads], [0, 8, 16, 24, 32, 40]
                )
                self.assertEqual(
                    (call.opcode, call.operands), ("assam_helper", (ADD_CARRY,))
                )
                self.assertEqual([i.operands[1] for i in stores], results)
                self.assertEqual([i.operands[0].offset for i in stores], [0, 8])
                self.assertTrue(all(i.source_index == 3 for i in items))

    # {"責務": "最後の命令のhcallは、helperを呼ばず書込みもせず、invalid_jump_targetのtrapだけになることを確かめる", "処理": ["index=count-1で下ろす"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_last_instruction_is_invalid_jump_target_only(self):
        mapping = TargetMappingLoader().load(TARGETS / TABLES["x86"])
        items = lower_helper_call(
            mapping.target, mapping.resources.frame_slot, ADD_CARRY, 9, 10
        )
        self.assertEqual(
            [(i.opcode, i.operands) for i in items], [("assam_trap", (2,))]
        )

    # {"責務": "PowerPC64と未知のターゲットはValueErrorになることを確かめる", "処理": ["PowerPC64と架空のtargetで下ろす"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_out_of_scope_targets_are_rejected(self):
        mapping = TargetMappingLoader().load(TARGETS / TABLES["ppc"])
        with self.assertRaises(ValueError):
            lower_helper_call(
                mapping.target, mapping.resources.frame_slot, ADD_CARRY, 0, 5
            )
        with self.assertRaises(ValueError):
            lower_helper_call(
                {"architecture": "x", "profile": "y"}, lambda n, a: None, 1, 0, 5
            )

    # {"責務": "出荷する表は変わらず、helper集合が空ならhcallはunknown_helper trapのままになることを確かめる", "処理": ["集合なしと集合ありで展開を比べる", "集合外の番号はtrapのまま"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_shipped_tables_keep_unknown_helper_trap(self):
        program = CoreParser().parse(f"hcall {ADD_CARRY}\nhalt\n")
        for key in EXPECTED:
            with self.subTest(isa=key):
                expander = MappingExpander(
                    TargetMappingLoader().load(TARGETS / TABLES[key])
                )
                instruction = program.instructions[0]
                plain = expander.expand_instruction(instruction, 0)
                self.assertEqual(
                    [(i.opcode, i.operands[0]) for i in plain], [("assam_trap", 3)]
                )
                self.assertEqual(
                    expand_with_helpers(expander, instruction, 0, 2, ()), plain
                )
                self.assertEqual(
                    expand_with_helpers(expander, instruction, 0, 2, {ADD_CARRY + 5}),
                    plain,
                )
                lowered = expand_with_helpers(expander, instruction, 0, 2, HELPER_SET)
                self.assertIn("assam_helper", [i.opcode for i in lowered])


class HelperProgramsTest(unittest.TestCase):
    # {"責務": "L4のhelperプログラムが、意図した結果(停止・各trap)をCoreVMで出し、呼出し回数の表と整合することを確かめる", "処理": ["各プログラムをCoreVMで実行", "trap種別を期待と照合", "呼出し回数の表に全プログラムがあることを確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_programs_exercise_intended_outcomes(self):
        self.assertEqual(set(HELPER_PROGRAMS), set(HELPER_EXPECTED_CALLS))
        traps = {
            "helper_copy_checked_trap_explicit": "explicit",
            "helper_last_instruction_add_carry": "invalid_jump_target",
            "helper_last_instruction_copy_checked": "invalid_jump_target",
            "helper_unregistered_number": "unknown_helper",
            "helper_unregistered_copy_checked": "unknown_helper",
        }
        for name, text in HELPER_PROGRAMS.items():
            with self.subTest(program=name):
                observation = CoreVM(
                    CoreParser().parse(text),
                    memory_bytes=MEMORY_BYTES,
                    segments=[],
                    max_steps=10_000,
                    helpers=helper_set_for(name),
                ).run()
                if name in traps:
                    self.assertEqual(observation["trap"]["kind"], traps[name])
                else:
                    self.assertEqual(observation["status"], "halted")

    # {"責務": "copy_checkedのstatusが0・1・2・3のすべてで試験されることを確かめる", "処理": ["statusごとのプログラムのr1を集める", "集合が{0,1,2,3}になることを確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_copy_checked_covers_all_statuses(self):
        statuses = set()
        for name, text in HELPER_PROGRAMS.items():
            if not name.startswith("helper_copy_checked"):
                continue
            observation = CoreVM(
                CoreParser().parse(text),
                memory_bytes=MEMORY_BYTES,
                segments=[],
                max_steps=10_000,
                helpers=HELPER_SET,
            ).run()
            statuses.add(int(observation["registers"][1]))
        self.assertEqual(statuses, {0, 1, 2, 3})


if __name__ == "__main__":
    unittest.main()
