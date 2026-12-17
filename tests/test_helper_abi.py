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
from assam.core_program_check import CoreProgramValidator  # noqa: E402
from assam.runtime_helpers import check_helper_numbers  # noqa: E402
from assam.translator.helper_abi import (  # noqa: E402
    expand_with_helpers,
    has_helper_abi,
    lower_helper_call,
)
from assam.translator.unsupported_error import UnsupportedCoreInstruction  # noqa: E402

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


ALL_TABLES = dict(TABLES, fpga="custom-fpga-mini-v1.mapping.json")
ADD_CARRY_PLUS_FIVE = ADD_CARRY + 5
# 登録番号・未登録番号・通常命令を含む試験プログラム(末尾はhalt)
MIXED_PROGRAM = f"const r1, 5\nhcall {ADD_CARRY}\nhcall {ADD_CARRY_PLUS_FIVE}\nhalt\n"


# {"責務": "展開の結果か例外の型を1つの値にする(比較用)", "処理": ["関数を呼び、例外ならその型名を返す"], "引数": ["run: 引数なしの関数"], "戻り値": ["結果の列、または例外の型名"], "副作用": [], "エラー": []}
def _outcome(run):
    try:
        return run()
    except UnsupportedCoreInstruction as exc:
        return ("unsupported", exc.index, exc.reason)


# {"責務": "表の名前からTargetMappingを読み込む", "処理": ["examples/targets配下の対応表をTargetMappingLoaderで読む"], "引数": ["key: TABLESかALL_TABLESの鍵"], "戻り値": ["TargetMapping"], "副作用": [], "エラー": ["読込み失敗はValueError"]}
def _load(key):
    return TargetMappingLoader().load(TARGETS / ALL_TABLES[key])


class RegisteredHcallExpansionTest(unittest.TestCase):
    # {"責務": "helper集合が空のMappingExpanderは、5つの出荷表すべてで従来の表経路と完全に同じ結果を返すことを確かめる", "処理": ["登録番号と未登録番号を含むプログラムを、表だけの展開と比べる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_empty_helpers_match_table_path_on_all_shipped_tables(self):
        program = CoreParser().parse(MIXED_PROGRAM)
        for key in ALL_TABLES:
            with self.subTest(table=key):
                mapping = _load(key)
                plain = _outcome(
                    lambda: [
                        item
                        for index, instruction in enumerate(program.instructions)
                        for item in MappingExpander(mapping).expand_instruction(
                            instruction, index
                        )
                    ]
                )
                self.assertEqual(
                    _outcome(lambda: MappingExpander(mapping).expand(program)), plain
                )
                self.assertEqual(
                    _outcome(
                        lambda: MappingExpander(mapping, helpers=()).expand(program)
                    ),
                    plain,
                )

    # {"責務": "x86-64・ARM64・RISC-V64で、登録番号はassam_helper、未登録番号はunknown_helperのassam_trapになることを確かめる", "処理": ["helper集合付きで展開する", "登録番号の項目と未登録番号のtrapを照合する"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_three_isas_lower_registered_and_trap_unregistered(self):
        program = CoreParser().parse(MIXED_PROGRAM)
        for key in EXPECTED:
            with self.subTest(isa=key):
                expanded = MappingExpander(_load(key), helpers=HELPER_SET).expand(
                    program
                )
                helper_calls = [
                    (i.opcode, i.operands)
                    for i in expanded
                    if i.opcode == "assam_helper"
                ]
                self.assertEqual(helper_calls, [("assam_helper", (ADD_CARRY,))])
                traps = [i.operands for i in expanded if i.opcode == "assam_trap"]
                self.assertEqual([t[0] for t in traps], [3])
                self.assertIn(ADD_CARRY_PLUS_FIVE, traps[0])
                self.assertEqual(expanded[-1].opcode, "assam_halt")

    # {"責務": "PowerPC64とcustom-fpga-miniで、登録番号のhcallはABI無しとしてUnsupportedCoreInstructionになり、文面に番号が入ることを確かめる", "処理": ["登録番号を含むプログラムを展開する", "例外の型・index・番号を照合する"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_targets_without_abi_reject_registered_hcall(self):
        self.assertFalse(has_helper_abi(_load("ppc").target))
        self.assertFalse(has_helper_abi(_load("fpga").target))
        program = CoreParser().parse(f"const r1, 1\nhcall {ADD_CARRY}\nhalt\n")
        for key in ("ppc", "fpga"):
            with self.subTest(table=key):
                with self.assertRaises(UnsupportedCoreInstruction) as ctx:
                    MappingExpander(_load(key), helpers=HELPER_SET).expand(program)
                self.assertEqual(ctx.exception.index, 1)
                self.assertIn(str(ADD_CARRY), str(ctx.exception))
                self.assertIn("runtime helper ABI", str(ctx.exception))

    # {"責務": "ABI無しの対象でも、登録番号が最後の命令ならUnsupportedCoreInstructionになることを確かめる(末尾shortcutより先に拒否する)", "処理": ["登録番号を最後の命令に置いて展開する"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_registered_last_hcall_rejected_before_shortcut(self):
        program = CoreParser().parse(f"hcall {ADD_CARRY}\n")
        for key in ("ppc", "fpga"):
            with self.subTest(table=key):
                with self.assertRaises(UnsupportedCoreInstruction) as ctx:
                    MappingExpander(_load(key), helpers=HELPER_SET).expand(program)
                self.assertEqual(ctx.exception.index, 0)

    # {"責務": "ABI無しの対象でも、未登録番号と空集合はunknown_helper trapのままになることを確かめる", "処理": ["未登録番号を集合ありと空で展開する"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_unregistered_and_empty_stay_unknown_helper_on_abi_less_targets(self):
        program = CoreParser().parse(f"hcall {ADD_CARRY_PLUS_FIVE}\nhalt\n")
        with self.subTest(table="ppc"):
            for helpers in ((), HELPER_SET):
                expanded = MappingExpander(_load("ppc"), helpers=helpers).expand(
                    program
                )
                self.assertEqual(expanded[0].opcode, "assam_trap")
                self.assertEqual(expanded[0].operands[0], 3)
                self.assertIn(ADD_CARRY_PLUS_FIVE, expanded[0].operands)
                self.assertEqual(expanded[-1].opcode, "assam_halt")
        # custom-fpga-miniの表はhcallを未対応(unsupported)と宣言しているので、表の判定がそのまま残る
        with self.subTest(table="fpga"):
            for helpers in ((), HELPER_SET):
                with self.assertRaises(UnsupportedCoreInstruction) as ctx:
                    MappingExpander(_load("fpga"), helpers=helpers).expand(program)
                self.assertIn("minimal custom target", ctx.exception.reason)

    # {"責務": "不正なhelper集合(負数・2^32・bool・重複・未実装)はValueErrorになることを確かめる", "処理": ["各不正値でMappingExpanderを作る"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_invalid_helper_sets_are_rejected(self):
        mapping = _load("x86")
        bad_sets = [
            [-1],
            [2**32],
            [True],
            [ADD_CARRY, ADD_CARRY],
            [0xFFFF0003],
        ]
        for helpers in bad_sets:
            with self.subTest(helpers=helpers):
                with self.assertRaises(ValueError):
                    MappingExpander(mapping, helpers=helpers)
        with self.assertRaises(ValueError):
            check_helper_numbers([ADD_CARRY, 0xFFFF0003])

    # {"責務": "ABI判定が対象別の表と一致することを確かめる", "処理": ["3ISAはTrue、PowerPC64とcustom-fpgaはFalseにする"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_has_helper_abi_matches_expected_targets(self):
        for key in EXPECTED:
            with self.subTest(isa=key):
                self.assertTrue(has_helper_abi(_load(key).target))
        self.assertFalse(has_helper_abi({"architecture": "x", "profile": "y"}))

    # {"責務": "MappingExpanderのhelpers付き展開が、expand_with_helpersと同じ結果になることを確かめる", "処理": ["3ISAで両方の経路の出力を比べる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_expander_matches_expand_with_helpers(self):
        program = CoreParser().parse(MIXED_PROGRAM)
        for key in EXPECTED:
            with self.subTest(isa=key):
                mapping = _load(key)
                via_expander = MappingExpander(mapping, helpers=HELPER_SET).expand(
                    program
                )
                via_function = [
                    item
                    for index, instruction in enumerate(program.instructions)
                    for item in expand_with_helpers(
                        MappingExpander(mapping),
                        instruction,
                        index,
                        len(program.instructions),
                        HELPER_SET,
                    )
                ]
                self.assertEqual(via_expander, via_function)
                CoreProgramValidator().check(program)


if __name__ == "__main__":
    unittest.main()
