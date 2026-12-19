"""tools/roadmap_status.py の表解析と集計を確認するテスト。"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import roadmap_status  # noqa: E402

SAMPLE = """# 見出し

| WP  | 件名   | Issue | 前提 | ブロック | 優先 |
| --- | ------ | ----- | ---- | -------- | ---- |
| A1  | 完了確認 | #28 | —    | —        | P0   |
| B1  | 型付き | #10   | A2   | —        | 高   |
| B2  | 中の作業 | #1  | B1   | —        | 中   |
| B3  | 別の中 | #2    | B1   | —        | 中   |

本文の行。
| X1  | 表の外 | #7 | — | — | 低 |
"""


# {"責務": "テスト用の表を含むファイルを一時ディレクトリに作る", "処理": ["tmp_path直下に計画Markdownを書く", "そのパスを返す"], "引数": ["tmp_path: pytestの一時ディレクトリ", "text: 書き込む本文"], "戻り値": ["作成したファイルのPath"], "副作用": ["一時ディレクトリにファイルを作る"], "エラー": ["なし"]}
def write_plan(tmp_path, text):
    path = tmp_path / "実装計画.md"
    path.write_text(text, encoding="utf-8")
    return path


def test_parse_rows_reads_table_and_stops_at_table_end():
    rows = roadmap_status.parse_rows(SAMPLE)
    assert [row["WP"] for row in rows] == ["A1", "B1", "B2", "B3"]
    assert rows[0] == {
        "WP": "A1",
        "件名": "完了確認",
        "Issue": "#28",
        "前提": "—",
        "ブロック": "—",
        "優先": "P0",
    }


def test_parse_rows_returns_empty_without_table():
    assert roadmap_status.parse_rows("# 表なし\n\n本文\n") == []


def test_summarize_counts_and_ids_per_priority():
    summary = roadmap_status.summarize(roadmap_status.parse_rows(SAMPLE))
    assert summary["total"] == 4
    assert summary["counts"] == {"P0": 1, "高": 1, "中": 2}
    assert summary["ids"] == {"P0": ["A1"], "高": ["B1"], "中": ["B2", "B3"]}


def test_main_text_output(tmp_path, capsys):
    path = write_plan(tmp_path, SAMPLE)
    assert roadmap_status.main(["--file", str(path)]) == 0
    out = capsys.readouterr().out
    assert "WP総数: 4" in out
    assert "優先 中: 2件 [B2, B3]" in out


def test_main_json_output(tmp_path, capsys):
    path = write_plan(tmp_path, SAMPLE)
    assert roadmap_status.main(["--format", "json", "--file", str(path)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["total"] == 4
    assert data["counts"]["中"] == 2


def test_main_does_not_modify_input(tmp_path):
    path = write_plan(tmp_path, SAMPLE)
    roadmap_status.main(["--file", str(path)])
    assert path.read_text(encoding="utf-8") == SAMPLE


def test_parse_real_plan_has_rows():
    text = (ROOT / "doc" / "jp" / "設計" / "実装計画.md").read_text(encoding="utf-8")
    assert len(roadmap_status.parse_rows(text)) >= 1
