"""命令×ターゲットの対応差分マトリクスの検査。

examples/targets の既存の表で、行数（基底29命令＋見出し）、JSONの形、CLI(target-matrix)の終了コードを確かめる。
"""

import contextlib
import io
import json
import unittest
from pathlib import Path

from assam import cli, target_matrix
from assam.instruction_set import InstructionSet

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ROOT / "examples" / "targets"


class TargetMatrixTest(unittest.TestCase):
    def test_markdown_has_header_and_29_instruction_rows(self):
        text = target_matrix.matrix_markdown(TARGETS)
        lines = text.splitlines()
        basis = sorted(InstructionSet().core_v1_definitions())
        self.assertEqual(len(basis), 29)
        # 見出し行と区切り行の2行に、基底29命令の行が続く
        self.assertEqual(len(lines), 2 + 29)
        self.assertTrue(lines[0].startswith("| 命令 |"))
        data_rows = lines[2:]
        self.assertEqual([row.split(" | ")[0].lstrip("| ") for row in data_rows], basis)

    def test_json_shape(self):
        matrix = target_matrix.matrix_rows(TARGETS)
        self.assertEqual(set(matrix), {"targets", "rows"})
        self.assertEqual(matrix["targets"], sorted(matrix["targets"]))
        self.assertEqual(len(matrix["rows"]), 29)
        for row in matrix["rows"]:
            self.assertEqual(set(row), {"instruction", "cells"})
            self.assertEqual(set(row["cells"]), set(matrix["targets"]))
            self.assertTrue(set(row["cells"].values()) <= {"yes", "no"})

    def test_cli_exits_zero_in_both_formats(self):
        for fmt in ("markdown", "json"):
            with self.subTest(format=fmt):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    code = cli.main(["target-matrix", str(TARGETS), "--format", fmt])
                self.assertEqual(code, 0)
                if fmt == "json":
                    self.assertIn("rows", json.loads(out.getvalue()))


if __name__ == "__main__":
    unittest.main()
