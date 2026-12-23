"""target-unsupported（表ごとの未対応命令の報告）の検査。

未対応ありの一時表と全対応の一時表の2件で、関数の戻り値・text・JSONを確かめる。
CLIの結果が関数の結果と一致することも確かめる。
"""

import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from assam import cli, target_tools

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ROOT / "examples" / "targets"
PARTIAL = "custom-fpga-mini-v1.mapping.json"
FULL = "x86-64-sysv-v1.mapping.json"


class UnsupportedReportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        # 未対応ありの表と全対応の表を、一時ディレクトリにだけ置く
        shutil.copy(TARGETS / PARTIAL, self.directory / PARTIAL)
        shutil.copy(TARGETS / FULL, self.directory / FULL)

    def test_partial_table_lists_its_unsupported_instructions(self):
        rows = {
            row["table"]: row for row in target_tools.unsupported_report(self.directory)
        }
        partial = rows[PARTIAL]["unsupported"]
        self.assertEqual(len(partial), 25)
        self.assertEqual(partial, sorted(partial))
        self.assertNotIn("const", partial)
        self.assertNotIn("add", partial)

    def test_full_table_has_no_unsupported_instructions(self):
        rows = {
            row["table"]: row for row in target_tools.unsupported_report(self.directory)
        }
        self.assertEqual(rows[FULL]["unsupported"], [])

    def test_counts_match_the_existing_listing(self):
        listing = {
            item["file"]: item for item in target_tools.list_tables(self.directory)
        }
        for row in target_tools.unsupported_report(self.directory):
            self.assertEqual(
                len(row["unsupported"]), listing[row["table"]]["uncovered"]
            )

    def test_rows_have_only_table_and_unsupported_keys(self):
        for row in target_tools.unsupported_report(self.directory):
            self.assertEqual(set(row), {"table", "unsupported"})

    def test_text_has_one_line_per_table(self):
        rows = target_tools.unsupported_report(self.directory)
        lines = target_tools.format_unsupported_text(rows).splitlines()
        self.assertEqual(len(lines), 2)
        # 表はファイル名の昇順に並ぶ
        self.assertTrue(lines[0].startswith(f"{PARTIAL}: 未対応 25 件 "))
        self.assertEqual(lines[1], f"{FULL}: 未対応 0 件 なし")


class UnsupportedReportCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        shutil.copy(TARGETS / PARTIAL, self.directory / PARTIAL)
        shutil.copy(TARGETS / FULL, self.directory / FULL)

    def run_cli(self, argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(argv)
        return code, out.getvalue()

    def test_text_matches_the_function(self):
        code, text = self.run_cli(["target-unsupported", str(self.directory)])
        self.assertEqual(code, 0)
        expected = target_tools.format_unsupported_text(
            target_tools.unsupported_report(self.directory)
        )
        self.assertEqual(text.rstrip("\n"), expected)

    def test_json_matches_the_function(self):
        code, text = self.run_cli(
            ["target-unsupported", str(self.directory), "--format", "json"]
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            json.loads(text), target_tools.unsupported_report(self.directory)
        )

    def test_default_directory_exits_zero(self):
        code, text = self.run_cli(["target-unsupported", str(TARGETS)])
        self.assertEqual(code, 0)
        self.assertIn("custom-fpga-mini-v1.mapping.json: 未対応 25 件", text)


if __name__ == "__main__":
    unittest.main()
