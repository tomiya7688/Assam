"""対応表schema v5の index_jump（jrの範囲検査と飛び石表への委譲、PRO-39）のloader・expander・逆変換を検査する。

ここでは表の形と展開・逆変換だけを確かめる。ISAごとの下ろし方と実行の意味はL4で検査する(未実施)。
"""

import copy
import json
import unittest
from pathlib import Path

try:
    import jsonschema
except ImportError:  # 開発依存が無い環境では検査しない
    jsonschema = None

from assam.core_parser import CoreParser
from assam.translator import (
    MappingExpander,
    TargetLifter,
    TargetMappingLoader,
)

# jrの1項目だけを持つ架空の表。index_jumpはv5でだけ使える
INDEX_JUMP_FIXTURE = {
    "schema_version": 5,
    "core_profile": {"name": "Assam Core", "version": "1"},
    "registry_schema_version": 3,
    "target": {"architecture": "fixture", "profile": "index"},
    "resources": {
        "scratch": ["t0"],
        "reserved": ["sp"],
        "register_map": {"r1": "x1", "r3": "x3"},
    },
    "mappings": [
        {
            "target_mapping_id": "assam.core.1.jr",
            "variants": [
                {
                    "when": {},
                    "sequence": [{"index_jump": {"kind": "core_reg", "index": 0}}],
                }
            ],
        },
    ],
}


def index_mapping(version=5, reference=None):
    # {"責務": "fixtureを複製し、版と参照を差し替えて表を読む", "処理": ["深いコピーを作る", "版と参照を書き換える", "loaderで読む"], "引数": ["version: schema_version", "reference: index_jumpの参照(省略時は核レジスタ0)"], "戻り値": ["読み込んだ表"], "副作用": [], "エラー": ["不正な表はloaderがValueError"]}
    value = copy.deepcopy(INDEX_JUMP_FIXTURE)
    value["schema_version"] = version
    if reference is not None:
        value["mappings"][0]["variants"][0]["sequence"] = [{"index_jump": reference}]
    return TargetMappingLoader().load_dict(value)


class IndexJumpTest(unittest.TestCase):
    # {"責務": "v5の表を読めること、v4では拒否されることを確かめる", "処理": ["v5で読む", "v4で読むと失敗する"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_v5_accepts_index_jump_and_v4_rejects_it(self):
        index_mapping(version=5)
        with self.assertRaises(ValueError):
            index_mapping(version=4)

    # {"責務": "index_jumpの参照がレジスタ(核レジスタかscratch)だけを許し、核スロットを拒否することを確かめる", "処理": ["核スロットを参照する表を読む(ValueError)", "scratchを参照する表は読めることを確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_reference_must_be_a_register(self):
        with self.assertRaises(ValueError):
            index_mapping(reference={"kind": "core_slot", "index": 0})
        index_mapping(reference={"kind": "scratch", "index": 0})

    # {"責務": "jr r3が、index_jump項目とレジスタ3の束縛に展開されることを確かめる", "処理": ["jr r3を展開する", "命令名と束縛のレジスタ番号を確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_jr_expands_to_index_jump_with_the_register(self):
        mapping = index_mapping()
        items = MappingExpander(mapping).expand(CoreParser().parse("jr r3\n"))
        self.assertEqual([i.opcode for i in items], ["assam_index_jump"])
        self.assertEqual(items[0].operands, ("x3",))

    # {"責務": "展開したjrを逆変換すると元のjr r3に戻ることを確かめる(L3)", "処理": ["展開する", "逆変換する", "命令列を比べる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_jr_round_trips(self):
        mapping = index_mapping()
        program = CoreParser().parse("jr r3\n")
        items = MappingExpander(mapping).expand(program)
        lifted = TargetLifter(mapping).lift(items, {})
        self.assertEqual(
            [(i.opcode, i.operands) for i in lifted.instructions],
            [(i.opcode, i.operands) for i in program.instructions],
        )


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(
    jsonschema is not None, "schema check needs the dev dependency jsonschema"
)
class IndexJumpSchemaTest(unittest.TestCase):
    # {"責務": "v5のschemaがindex_jump項目を受け、v4のschemaは受けないことを確かめる", "処理": ["v5とv4のschemaを読む", "同じindex_jumpの表を両方で検査する", "v5だけ合格することを確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_v5_schema_accepts_index_jump_and_v4_rejects_it(self):
        value = copy.deepcopy(INDEX_JUMP_FIXTURE)
        schemas = {
            5: ROOT / "assam" / "data" / "target-mapping-v5.schema.json",
            4: ROOT / "assam" / "data" / "target-mapping-v4.schema.json",
        }
        for version, path in schemas.items():
            with self.subTest(version=version):
                schema = json.loads(path.read_text(encoding="utf-8"))
                table = dict(value, schema_version=version)
                validator = jsonschema.Draft202012Validator(schema)
                valid = validator.is_valid(table)
                self.assertEqual(valid, version == 5)


if __name__ == "__main__":
    unittest.main()
