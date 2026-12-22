"""target-isa-summary（ISAごとの命令数要約）の検査。

同梱の対応表をISAごとに数え、text と Markdown の表示を確かめる。
数値は list_tables（target-list）の行を合計した値と一致することも確かめる。
"""

import contextlib
import io
import json
import unittest
from pathlib import Path

from assam import cli, target_tools

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ROOT / "examples" / "targets"


class IsaSummaryTest(unittest.TestCase):
    def test_groups_by_architecture_in_name_order(self):
        rows = target_tools.isa_summary(TARGETS)
        isas = [row["isa"] for row in rows]
        self.assertEqual(isas, sorted(isas))
        self.assertEqual(len(rows), 5)
        self.assertEqual(sum(row["tables"] for row in rows), 5)

    def test_totals_match_the_table_listing(self):
        listing = target_tools.list_tables(TARGETS)
        rows = target_tools.isa_summary(TARGETS)
        self.assertEqual(
            sum(row["implemented"] for row in rows),
            sum(item["implemented"] for item in listing),
        )
        self.assertEqual(
            sum(row["uncovered"] for row in rows),
            sum(item["uncovered"] for item in listing),
        )

    def test_custom_table_counts_match_listing(self):
        rows = {row["isa"]: row for row in target_tools.isa_summary(TARGETS)}
        custom = rows["softcore-fpga"]
        self.assertEqual(custom["tables"], 1)
        self.assertEqual(custom["implemented"], 4)
        self.assertEqual(custom["uncovered"], 25)

    def test_text_format_has_one_line_per_isa(self):
        rows = target_tools.isa_summary(TARGETS)
        text = target_tools.format_isa_text(rows)
        lines = text.splitlines()
        self.assertEqual(len(lines), len(rows))
        self.assertIn("softcore-fpga: tables 1, implemented 4, uncovered 25", lines)

    def test_markdown_format_is_a_table(self):
        rows = target_tools.isa_summary(TARGETS)
        lines = target_tools.format_isa_markdown(rows).splitlines()
        self.assertEqual(lines[0], "| ISA | 表の数 | 実装命令数 | 未対応命令数 |")
        self.assertEqual(lines[1], "| --- | --- | --- | --- |")
        self.assertEqual(len(lines), len(rows) + 2)
        self.assertIn("| softcore-fpga | 1 | 4 | 25 |", lines)

    def test_rows_are_json_serializable(self):
        json.dumps(target_tools.isa_summary(TARGETS))


class IsaSummaryCliTest(unittest.TestCase):
    def run_cli(self, argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(argv)
        return code, out.getvalue()

    def test_default_is_text(self):
        code, text = self.run_cli(["target-isa-summary", str(TARGETS)])
        self.assertEqual(code, 0)
        self.assertIn("softcore-fpga: tables 1, implemented 4, uncovered 25", text)

    def test_markdown_option(self):
        code, text = self.run_cli(
            ["target-isa-summary", str(TARGETS), "--format", "markdown"]
        )
        self.assertEqual(code, 0)
        self.assertTrue(text.startswith("| ISA |"))


if __name__ == "__main__":
    unittest.main()
