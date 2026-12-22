"""ターゲット対応表の網羅表(Markdown)の検査。

一時ディレクトリに小さな表を置き、表の行・列・並びを確かめる。
未対応が0件の表、CLI(target-coverage-md)の出力が関数の戻り値と一致することも確かめる。
"""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from assam import cli, target_tools

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ROOT / "examples" / "targets"
RISCV = TARGETS / "riscv64-rv64im-v1.mapping.json"
CUSTOM = TARGETS / "custom-fpga-mini-v1.mapping.json"
HEADER = [
    "| target | 実装数 | 未対応数 | 総数 | 未対応命令 |",
    "| --- | ---: | ---: | ---: | --- |",
]


# {"責務": "一時ディレクトリに、既存の表を複製して別名で置く", "処理": ["元の表を読む", "ファイル名とtarget名を指定して書き出す"], "引数": ["directory: 置き場", "name: ファイル名", "source: 複製元の表", "architecture: 書き換えるtarget名"], "戻り値": ["なし"], "副作用": ["ファイルを書く"], "エラー": []}
def write_copy(directory, name, source, architecture):
    data = json.loads(Path(source).read_text(encoding="utf-8"))
    data["target"]["architecture"] = architecture
    (Path(directory) / name).write_text(json.dumps(data), encoding="utf-8")


class CoverageMarkdownTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        # ファイル名の順と target 名の順を逆にして、target名で並ぶことを確かめる
        write_copy(self.dir, "z-riscv.mapping.json", RISCV, "riscv64")
        write_copy(self.dir, "a-fpga.mapping.json", CUSTOM, "softcore-fpga")

    def tearDown(self):
        self._tmp.cleanup()

    def test_header_and_one_row_per_target_sorted_by_target_name(self):
        text = target_tools.coverage_markdown(self.dir)
        lines = text.splitlines()
        self.assertEqual(lines[:2], HEADER)
        self.assertEqual(len(lines), 4)
        self.assertTrue(lines[2].startswith("| riscv64/rv64im | "))
        self.assertTrue(lines[3].startswith("| softcore-fpga/mini-v1 | "))
        self.assertTrue(text.endswith("\n"))

    def test_counts_come_from_summary(self):
        lines = target_tools.coverage_markdown(self.dir).splitlines()
        self.assertEqual(lines[2], "| riscv64/rv64im | 29 | 0 | 29 | なし |")
        names = ", ".join(
            sorted(
                target_tools.summary(target_tools.load_mapping(CUSTOM))[
                    "uncovered_core_instructions"
                ]
            )
        )
        self.assertEqual(
            lines[3],
            f"| softcore-fpga/mini-v1 | 4 | 25 | 29 | {names} |",
        )

    def test_zero_uncovered_target_shows_none(self):
        text = target_tools.coverage_markdown(self.dir)
        self.assertNotIn("softcore-fpga/mini-v1 | 4 | 25 | 29 | なし", text)
        self.assertIn("| riscv64/rv64im | 29 | 0 | 29 | なし |", text)

    def test_empty_directory_gives_header_only(self):
        with tempfile.TemporaryDirectory() as empty:
            self.assertEqual(
                target_tools.coverage_markdown(empty), "\n".join(HEADER) + "\n"
            )


class CoverageMarkdownCliTest(unittest.TestCase):
    def test_cli_output_equals_function_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_copy(tmp, "fpga.mapping.json", CUSTOM, "softcore-fpga")
            expected = target_tools.coverage_markdown(Path(tmp))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                cli.main(["target-coverage-md", tmp])
            self.assertEqual(out.getvalue(), expected)

    def test_cli_default_directory_lists_bundled_tables(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(["target-coverage-md", str(TARGETS)])
        lines = out.getvalue().splitlines()
        self.assertEqual(lines[:2], HEADER)
        self.assertEqual(len(lines), 2 + 5)


if __name__ == "__main__":
    unittest.main()
