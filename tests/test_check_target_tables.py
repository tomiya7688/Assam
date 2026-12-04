"""v1対応表のCIゲート(tools/check_target_tables.py)の検査。

出荷表がすべて合格すること、網羅に欠けた表と読めない表が不合格になることを確かめる。
"""

import copy
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "check_target_tables", ROOT / "tools" / "check_target_tables.py"
)
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)
X86 = ROOT / "examples/targets/x86-64-sysv-v1.mapping.json"


class CheckTargetTablesTest(unittest.TestCase):
    def test_every_shipped_v1_table_passes(self):
        self.assertGreaterEqual(len(gate.DEFAULT_TABLES), 4)
        for path in gate.DEFAULT_TABLES:
            with self.subTest(table=path.name):
                ok, line = gate.check_table(path)
                self.assertTrue(ok, line)
                self.assertTrue(line.startswith("ok "))

    def test_a_table_missing_a_core_mnemonic_fails_the_gate(self):
        # 通常opcodeを1つ欠くと、ゲートが失敗する(C3の受け入れ)
        document = json.loads(X86.read_text(encoding="utf-8"))
        document["mappings"] = [
            item
            for item in document["mappings"]
            if item["target_mapping_id"] != "assam.core.1.add"
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / X86.name
            path.write_text(json.dumps(document), encoding="utf-8")
            ok, line = gate.check_table(path)
        self.assertFalse(ok)
        self.assertIn("missing Core v1 mnemonics: add", line)

    def test_an_unreadable_table_fails_the_gate_without_raising(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "broken.mapping.json"
            path.write_text("{not json", encoding="utf-8")
            ok, line = gate.check_table(path)
        self.assertFalse(ok)
        self.assertTrue(line.startswith("FAIL broken.mapping.json"))

    def test_main_returns_one_when_any_table_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "broken.mapping.json"
            path.write_text("{}", encoding="utf-8")
            self.assertEqual(gate.main(["check_target_tables.py", str(path)]), 1)
        self.assertEqual(gate.main(["check_target_tables.py", str(X86)]), 0)


if __name__ == "__main__":
    unittest.main()
