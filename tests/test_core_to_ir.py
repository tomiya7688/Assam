"""Core v1 textからIR（JSON）への変換（assam core to-ir）の検査。

examples の1件がdictのIRになること、構文違反で終了1になること、full表記は未対応で終了1になること、派生名が基底命令へ展開されることを確かめる。
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from assam.core_to_ir import text_to_ir

ROOT = Path(__file__).resolve().parents[1]
SUM = ROOT / "examples" / "sum.core-v1.assam"

# full表記のCore v1 text（tests/test_core_names.py の FULL_TEXT と同じ名前の使い方）。
FULL_TEXT = "constant r1, 5\nhalt\n"


def run_to_ir(path, *extra):
    # {"責務": "assam core to-ir をサブプロセスで実行する", "処理": ["python -m assam.cli core to-ir を組み立てる", "ROOTを作業場所にして実行する"], "引数": ["path: 入力ファイルのPath", "extra: 追加の引数"], "戻り値": ["subprocess.CompletedProcess"], "副作用": ["子プロセスを起動する"], "エラー": []}
    return subprocess.run(
        [sys.executable, "-m", "assam.cli", "core", "to-ir", str(path), *extra],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


class CoreToIrTest(unittest.TestCase):
    def test_example_becomes_ir_dict_with_instructions(self):
        result = run_to_ir(SUM)
        self.assertEqual(result.returncode, 0, result.stderr)
        value = json.loads(result.stdout)
        self.assertIsInstance(value, dict)
        self.assertIn("instructions", value)

    def test_syntax_error_exits_one_with_error_on_stderr(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.assam"
            bad.write_text("no_such_opcode r1\n", encoding="utf-8")
            result = run_to_ir(bad)
        self.assertEqual(result.returncode, 1)
        self.assertIn("error:", result.stderr)

    def test_full_spelling_text_is_parsed(self):
        with tempfile.TemporaryDirectory() as tmp:
            full = Path(tmp) / "full.assam"
            full.write_text(FULL_TEXT, encoding="utf-8")
            result = run_to_ir(full, "--spelling", "full")
        self.assertEqual(result.returncode, 1)
        self.assertIn("未対応", result.stderr)

    def test_derived_name_is_lowered_to_base_instructions(self):
        # 派生名 sub を含むテキストがIRになり、instructions には基底命令だけが残ることを確かめる。
        ir = text_to_ir("sub r1, r2, r3\nhalt\n")
        self.assertIsInstance(ir, dict)
        opcodes = [item["opcode"] for item in ir["instructions"]]
        self.assertNotIn("sub", opcodes)
        self.assertIn("halt", opcodes)


if __name__ == "__main__":
    unittest.main()
