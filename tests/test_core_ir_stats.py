"""Core v1のIR統計（assam/core_ir_stats.py と `assam core ir-stats`）のテスト。"""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from assam import core_ir_stats
from assam.cli import main
from assam.ir import Program

# 命令3件（Jump・Halt・Halt）と label 1件（entry）を含むIR。
WITH_LABEL = {
    "instructions": [
        {"opcode": "Jump", "operands": ["entry"]},
        {"opcode": "Halt", "operands": []},
        {"opcode": "Halt", "operands": []},
    ],
    "labels": {"entry": 1},
}

# label を含まないIR。命令は2件。
WITHOUT_LABEL = {
    "instructions": [
        {"opcode": "Halt", "operands": []},
        {"opcode": "Halt", "operands": []},
    ],
}


class IrStatsTests(unittest.TestCase):
    # {
    #   "責務": "ir_statsが命令数とlabel数を返すことを確かめる",
    #   "処理": ["命令と label を含むIRを数える", "label無しのIRを数える"],
    #   "引数": {},
    #   "戻り値": "なし（assertで検査する）",
    #   "副作用": [],
    #   "エラー": ["期待と違えばAssertionError"]
    # }
    def test_counts_instructions_and_labels(self):
        self.assertEqual(
            core_ir_stats.ir_stats(WITH_LABEL),
            {"instructions": 3, "labels": 1},
        )

    def test_counts_zero_labels_when_labels_are_absent(self):
        self.assertEqual(
            core_ir_stats.ir_stats(WITHOUT_LABEL),
            {"instructions": 2, "labels": 0},
        )

    def test_accepts_program_instance(self):
        program = Program.from_dict(WITH_LABEL)
        self.assertEqual(
            core_ir_stats.ir_stats(program),
            {"instructions": 3, "labels": 1},
        )

    def test_rejects_invalid_ir(self):
        with self.assertRaises(ValueError):
            core_ir_stats.ir_stats(["not", "an", "object"])


class IrStatsCliTests(unittest.TestCase):
    # {
    #   "責務": "assam core ir-stats を main 経由で実行し、終了コードと標準出力を返す",
    #   "処理": ["IR JSONを一時ファイルに書く", "main(['core', 'ir-stats', ...])を呼ぶ", "標準出力を取り出す"],
    #   "引数": {"ir": "IRのdict", "extra": "追加の引数（リスト）"},
    #   "戻り値": "(終了コード, 標準出力)のtuple",
    #   "副作用": ["一時ファイルを作って消す"],
    #   "エラー": ["IRの形が不正ならValueErrorが伝わる"]
    # }
    def _run(self, ir, extra):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "program.json"
            path.write_text(json.dumps(ir), encoding="utf-8")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                result = main(["core", "ir-stats", str(path), *extra])
        return result, output.getvalue()

    def test_text_output_is_one_line(self):
        result, output = self._run(WITH_LABEL, [])
        self.assertEqual(result, 0)
        self.assertEqual(output, "instructions=3 labels=1\n")

    def test_text_output_without_label(self):
        result, output = self._run(WITHOUT_LABEL, ["--format", "text"])
        self.assertEqual(result, 0)
        self.assertEqual(output, "instructions=2 labels=0\n")

    def test_json_output(self):
        result, output = self._run(WITH_LABEL, ["--format", "json"])
        self.assertEqual(result, 0)
        self.assertEqual(json.loads(output), {"instructions": 3, "labels": 1})


if __name__ == "__main__":
    unittest.main()
