"""対応表schema v4（ABIの枠 frame・core_slot）のloader・expander・逆変換を、架空のfixture表で検査する(PRO-30)。"""

import copy
import unittest

from assam.core_parser import CoreParser
from assam.translator import (
    MappingExpander,
    ResourceMap,
    TargetLifter,
    TargetMappingLoader,
    TranslationError,
)
from assam.translator.expanded import FrameSlot

# 枠方式の架空のターゲット: 乗算の基底はrbp、一時はt0・t1。Core rnは枠のスロット8*(n-1)
FRAME_FIXTURE = {
    "schema_version": 4,
    "core_profile": {"name": "Assam Core", "version": "1"},
    "registry_schema_version": 3,
    "target": {"architecture": "fixture", "profile": "frame"},
    "resources": {
        "scratch": ["t0", "t1"],
        "reserved": ["sp", "bp"],
        "register_map": {},
        "abi": {"frame": "bp"},
    },
    "mappings": [
        {
            "target_mapping_id": "assam.core.1.add",
            "variants": [
                {
                    "when": {},
                    "sequence": [
                        {
                            "opcode": "load",
                            "operands": [
                                {"kind": "scratch", "index": 0},
                                {"kind": "core_slot", "index": 1},
                            ],
                        },
                        {
                            "opcode": "addm",
                            "operands": [
                                {"kind": "scratch", "index": 0},
                                {"kind": "core_slot", "index": 2},
                            ],
                        },
                        {
                            "opcode": "store",
                            "operands": [
                                {"kind": "core_slot", "index": 0},
                                {"kind": "scratch", "index": 0},
                            ],
                        },
                    ],
                }
            ],
        },
    ],
}


def frame_mapping(**changes):
    value = copy.deepcopy(FRAME_FIXTURE)
    for path, new in changes.items():
        keys = path.split("__")
        target = value
        for key in keys[:-1]:
            target = target[key]
        target[keys[-1]] = new
    return TargetMappingLoader().load_dict(value)


class FrameSchemaTest(unittest.TestCase):
    # {"責務": "枠方式の表が展開され、枠の番地になることを検査する", "処理": ["add r3, r1, r2 を展開", "FrameSlotの基底とオフセットを確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_core_slot_expands_to_frame_slots(self):
        mapping = frame_mapping()
        program = CoreParser().parse("add r3, r1, r2\n")
        items = MappingExpander(mapping).expand(program)
        self.assertEqual(items[0].opcode, "load")
        self.assertEqual(items[0].operands, ("t0", FrameSlot("bp", 0)))
        self.assertEqual(items[1].operands, ("t0", FrameSlot("bp", 8)))
        self.assertEqual(items[2].operands, (FrameSlot("bp", 16), "t0"))

    # {"責務": "枠方式の展開を逆変換すると、元のCore命令に戻ることを検査する", "処理": ["展開結果をlift", "Core命令列が一致することを確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_frame_expansion_lifts_back(self):
        mapping = frame_mapping()
        program = CoreParser().parse("add r3, r1, r2\n")
        items = MappingExpander(mapping).expand(program)
        lifted = TargetLifter(mapping).lift(items, {})
        self.assertEqual([i.opcode for i in lifted.instructions], ["add"])
        self.assertEqual(
            [tuple(o.index for o in i.operands) for i in lifted.instructions],
            [(3, 1, 2)],
        )

    # {"責務": "r0の読みは0の固定スロット、書きは捨てスロットへ展開されることを検査する(Q20)", "処理": ["r0を読む命令と書く命令を展開", "固定スロットの番地を確かめる", "逆変換で元の命令に戻ることを確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_r0_reads_zero_slot_and_writes_sink(self):
        mapping = frame_mapping()
        items = MappingExpander(mapping).expand(
            CoreParser().parse("add r3, r0, r2\nadd r0, r1, r2\n")
        )
        self.assertEqual(items[0].operands, ("t0", FrameSlot("bp", -8)))
        self.assertEqual(items[5].operands, (FrameSlot("bp", -16), "t0"))
        lifted = TargetLifter(mapping).lift(items, {})
        self.assertEqual(
            [tuple(o.index for o in i.operands) for i in lifted.instructions],
            [(3, 0, 2), (0, 1, 2)],
        )

    # {"責務": "版4以外で枠・core_slotを使うと拒否することを検査する", "処理": ["版3で枠を宣言", "版4の表でcore_slotを使わずに枠を宣言", "core_regと枠の混在"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_frame_needs_schema_v4(self):
        with self.assertRaisesRegex(ValueError, "schema_version 4"):
            frame_mapping(schema_version=3)
        with self.assertRaisesRegex(ValueError, "schema_version 4"):
            frame_mapping(schema_version=3, mappings=[])

    # {"責務": "core_slotを枠のない表で使うと拒否することを検査する", "処理": ["abi.frameを外す", "loaderがValueErrorを返すこと"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_core_slot_needs_frame(self):
        with self.assertRaisesRegex(ValueError, "needs resources.abi.frame"):
            frame_mapping(resources__abi={})

    # {"責務": "枠の表でcore_regを使うと拒否することを検査する", "処理": ["add項目をcore_regへ書き換える", "loaderがValueErrorを返すこと"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_frame_table_rejects_core_reg(self):
        value = copy.deepcopy(FRAME_FIXTURE)
        value["mappings"][0]["variants"][0]["sequence"][0]["operands"][1] = {
            "kind": "core_reg",
            "index": 1,
        }
        with self.assertRaisesRegex(ValueError, "must use core_slot"):
            TargetMappingLoader().load_dict(value)

    # {"責務": "枠の資源表にregister_mapがあれば拒否することを検査する", "処理": ["register_mapを非空にする", "ResourceMapがTranslationErrorを返すこと"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_frame_resources_reject_register_map(self):
        with self.assertRaisesRegex(TranslationError, "must not declare register_map"):
            ResourceMap({"r1": "x10"}, ["t0"], ["bp"], None, {"frame": "bp"})

    # {"責務": "枠の基底は予約レジスタでなければならないことを検査する", "処理": ["枠の基底をscratchにする", "ResourceMapがTranslationErrorを返すこと"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_frame_base_must_be_reserved(self):
        with self.assertRaisesRegex(TranslationError, "reserved register"):
            ResourceMap({}, ["t0", "bp"], ["sp"], None, {"frame": "bp"})


if __name__ == "__main__":
    unittest.main()
