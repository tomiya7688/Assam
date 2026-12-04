"""対応表のJSON Schema(assam/data/target-mapping-v4.schema.json)の検査。

出荷表がschemaに適合すること、形を崩した表が不合格になることを確かめる。
schemaは形と鍵の名前だけを見る。版ごとの制約と意味はloaderが検査する。
"""

import copy
import json
import unittest
from pathlib import Path

try:
    import jsonschema
except ImportError:  # 開発依存が無い環境では検査しない
    jsonschema = None

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "assam" / "data" / "target-mapping-v4.schema.json"
SCHEMA_V5_PATH = ROOT / "assam" / "data" / "target-mapping-v5.schema.json"
TABLES = sorted((ROOT / "examples" / "targets").glob("*-v1.mapping.json"))


@unittest.skipUnless(
    jsonschema is not None, "schema check needs the dev dependency jsonschema"
)
class TargetMappingSchemaTest(unittest.TestCase):
    # {"責務": "schemaの検査器を作り、出荷表を読む", "処理": ["schemaを読み、schema自体を検査する", "検査器を作る"], "引数": [], "戻り値": [], "副作用": ["ファイルを読む"], "エラー": []}
    @classmethod
    def setUpClass(cls):
        cls.schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator.check_schema(cls.schema)
        cls.validator = jsonschema.Draft202012Validator(cls.schema)
        cls.validator_v5 = jsonschema.Draft202012Validator(
            json.loads(SCHEMA_V5_PATH.read_text(encoding="utf-8"))
        )
        cls.base = json.loads(TABLES[0].read_text(encoding="utf-8"))

    def errors(self, document):
        # 表の版に合うschemaで検査する(v5はindex_jumpとnext_indexを含む)
        validator = (
            self.validator_v5 if document.get("schema_version") == 5 else self.validator
        )
        return list(validator.iter_errors(document))

    def test_every_shipped_v1_table_matches_the_schema(self):
        for path in TABLES:
            with self.subTest(table=path.name):
                self.assertEqual(
                    self.errors(json.loads(path.read_text(encoding="utf-8"))), []
                )

    def test_unknown_top_level_key_is_rejected(self):
        document = copy.deepcopy(self.base)
        document["extra"] = 1
        self.assertTrue(self.errors(document))

    def test_unknown_operand_kind_is_rejected(self):
        document = copy.deepcopy(self.base)
        document["mappings"][0]["variants"][0]["sequence"][0]["operands"] = [
            {"kind": "bogus", "index": 0}
        ]
        self.assertTrue(self.errors(document))

    def test_target_has_takes_a_feature_object_not_a_string(self):
        document = copy.deepcopy(self.base)
        document["mappings"][0]["variants"][0]["when"] = {"target_has": "div_native"}
        self.assertTrue(self.errors(document))

    def test_target_mapping_id_shape_is_enforced(self):
        document = copy.deepcopy(self.base)
        document["mappings"][0]["target_mapping_id"] = "Assam.Core.add"
        self.assertTrue(self.errors(document))

    def test_variant_with_both_sequence_and_unsupported_is_rejected(self):
        document = copy.deepcopy(self.base)
        variant = document["mappings"][0]["variants"][0]
        variant["unsupported"] = "reason"
        self.assertTrue(self.errors(document))


if __name__ == "__main__":
    unittest.main()
