"""ターゲット対応表の変更の影響一覧(Markdown)の検査。

一時ディレクトリに実在する表の複製を置き、追加・削除・変更・差分なしの4種類を確かめる。
CLI(target-diff --format markdown)の出力と終了コードが、関数の戻り値と一致することも確かめる。
"""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from assam import cli, target_tools

BASE = Path("examples/targets/riscv64-rv64im-v1.mapping.json")


def _write(directory: Path, name: str, data: dict) -> Path:
    path = directory / name
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def _without(data: dict, mnemonic: str) -> dict:
    copied = json.loads(json.dumps(data))
    copied["mappings"] = [
        entry
        for entry in copied["mappings"]
        if entry["target_mapping_id"] != f"assam.core.1.{mnemonic}"
    ]
    return copied


def _with_variants_of(data: dict, mnemonic: str, source: str) -> dict:
    copied = json.loads(json.dumps(data))
    donor = next(
        entry
        for entry in copied["mappings"]
        if entry["target_mapping_id"] == f"assam.core.1.{source}"
    )
    for entry in copied["mappings"]:
        if entry["target_mapping_id"] == f"assam.core.1.{mnemonic}":
            entry["variants"] = json.loads(json.dumps(donor["variants"]))
    return copied


class TargetImpactMarkdownTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.base = json.loads(BASE.read_text(encoding="utf-8"))

    def tearDown(self):
        self._tmp.cleanup()

    def _diff(self, before: dict, after: dict) -> dict:
        before_path = _write(self.dir, "before.mapping.json", before)
        after_path = _write(self.dir, "after.mapping.json", after)
        return target_tools.diff_mappings(
            target_tools.load_mapping(before_path),
            target_tools.load_mapping(after_path),
        )

    def _run_cli(self, before: dict, after: dict, extra=()):
        before_path = _write(self.dir, "before.mapping.json", before)
        after_path = _write(self.dir, "after.mapping.json", after)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["target-diff", str(before_path), str(after_path), *extra])
        return code, out.getvalue()

    def test_added_row(self):
        # before に add が無く、after にある → 追加
        diff = self._diff(_without(self.base, "add"), self.base)
        text = target_tools.impact_markdown(diff)
        self.assertEqual(
            text,
            "| 種別 | 命令名 | 詳細 |\n"
            "| --- | --- | --- |\n"
            "| 追加 | add | 変更後の表にだけある命令 |",
        )

    def test_removed_row(self):
        # before にだけ add がある → 削除
        diff = self._diff(self.base, _without(self.base, "add"))
        text = target_tools.impact_markdown(diff)
        self.assertEqual(
            text,
            "| 種別 | 命令名 | 詳細 |\n"
            "| --- | --- | --- |\n"
            "| 削除 | add | 変更前の表にだけある命令 |",
        )

    def test_changed_row(self):
        # 両方に and があるが、after の and の版が add と同じ → 変更
        after = _with_variants_of(self.base, "and", "add")
        diff = self._diff(self.base, after)
        self.assertEqual(diff["changed"], ["and"])
        text = target_tools.impact_markdown(diff)
        self.assertEqual(
            text,
            "| 種別 | 命令名 | 詳細 |\n"
            "| --- | --- | --- |\n"
            "| 変更 | and | 両方にあるが、変換の内容が違う命令 |",
        )

    def test_no_change(self):
        # 同じ表どうし → 「変更なし」の1行
        diff = self._diff(self.base, self.base)
        self.assertEqual(target_tools.impact_markdown(diff), "変更なし")

    def test_pipe_is_escaped(self):
        # 命令名の縦棒は表を壊さないように \| にする
        diff = {"added": ["a|b"], "removed": [], "changed": []}
        self.assertIn("| 追加 | a\\|b |", target_tools.impact_markdown(diff))

    def test_cli_markdown_matches_function(self):
        # CLIの出力(末尾の改行を除く)が関数の戻り値と一致し、差分があれば終了コード1
        after = _with_variants_of(self.base, "and", "add")
        code, out = self._run_cli(self.base, after, ("--format", "markdown"))
        diff = self._diff(self.base, after)
        self.assertEqual(out, target_tools.impact_markdown(diff) + "\n")
        self.assertEqual(code, 1)

    def test_cli_markdown_no_change_exit_zero(self):
        # 差分が無ければ「変更なし」を出し、終了コード0
        code, out = self._run_cli(self.base, self.base, ("--format", "markdown"))
        self.assertEqual(out, "変更なし\n")
        self.assertEqual(code, 0)

    def test_cli_default_json_unchanged(self):
        # 既定(--format 無し)は従来どおりJSONを出す
        after = _with_variants_of(self.base, "and", "add")
        code, out = self._run_cli(self.base, after)
        self.assertEqual(json.loads(out)["changed"], ["and"])
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
