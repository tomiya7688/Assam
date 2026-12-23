"""Core v1のIR検査（assam/core_ir_check.py と `assam core ir-check`）のテスト。"""

from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from assam.cli import main
from assam.core_ir_check import check_ir

# 正しいIR。命令2件と label 1件（entry）を含む。
VALID_IR = {
    "instructions": [
        {"opcode": "Jump", "operands": ["entry"]},
        {"opcode": "Halt", "operands": []},
    ],
    "labels": {"entry": 1},
}

# v2 なのに instructions が無いIR（必須キーの欠落）。
MISSING_INSTRUCTIONS_IR = {
    "schema_version": 2,
    "labels": {},
}


class IrCheckTests(unittest.TestCase):
    # {
    #   "責務": "check_irが正しいIRと必須キー欠落のIRを区別することを確かめる",
    #   "処理": ["正しいIRを検査する", "instructionsの無いv2のIRを検査する"],
    #   "引数": {},
    #   "戻り値": "なし（assertで検査する）",
    #   "副作用": [],
    #   "エラー": ["期待と違えばAssertionError"]
    # }
    def test_accepts_valid_ir(self):
        self.assertEqual(check_ir(VALID_IR), {"ok": True, "error": None})

    def test_rejects_ir_missing_required_key(self):
        result = check_ir(MISSING_INSTRUCTIONS_IR)
        self.assertFalse(result["ok"])
        self.assertIn("instructions", result["error"])


class IrCheckCliTests(unittest.TestCase):
    # {
    #   "責務": "assam core ir-check を main 経由で実行し、終了コードと標準出力を返す",
    #   "処理": ["ファイルを一時ディレクトリに書く", "main(['core', 'ir-check', ...])を呼ぶ", "標準出力を取り出す"],
    #   "引数": {"text": "ファイルに書く内容（文字列）"},
    #   "戻り値": "(終了コード, 標準出力)のtuple",
    #   "副作用": ["一時ファイルを作って消す"],
    #   "エラー": ["検査の不正は終了コード1と invalid: の標準出力で示す"]
    # }
    def _run(self, text):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "program.json"
            path.write_text(text, encoding="utf-8")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                result = main(["core", "ir-check", str(path)])
        return result, output.getvalue()

    def test_valid_file_prints_ok_and_exits_zero(self):
        result, output = self._run(
            '{"instructions": [{"opcode": "Halt", "operands": []}]}'
        )
        self.assertEqual(result, 0)
        self.assertEqual(output, "ok\n")

    def test_missing_required_key_prints_invalid_and_exits_one(self):
        result, output = self._run('{"schema_version": 2, "labels": {}}')
        self.assertEqual(result, 1)
        self.assertTrue(output.startswith("invalid: "))

    def test_malformed_json_file_prints_invalid_and_exits_one(self):
        result, output = self._run("{not json")
        self.assertEqual(result, 1)
        self.assertTrue(output.startswith("invalid: "))


if __name__ == "__main__":
    unittest.main()
