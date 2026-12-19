"""文書目次生成(tools/doc_toc.py)の回帰テスト。"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import doc_toc  # noqa: E402


def test_nesting_follows_heading_levels():
    text = "# 題名\n## 概要\n### 詳細\n#### 補足\n## 次\n"
    toc = doc_toc.build_toc(text)
    # レベル1は目次に入らず、2〜4だけが順序通りに並ぶ。
    assert toc == [
        (2, "概要", "概要"),
        (3, "詳細", "詳細"),
        (4, "補足", "補足"),
        (2, "次", "次"),
    ]
    assert doc_toc.render_toc(toc).splitlines() == [
        "- [概要](#概要)",
        "  - [詳細](#詳細)",
        "    - [補足](#補足)",
        "- [次](#次)",
    ]


def test_anchor_rules_for_ascii_and_japanese():
    # 小文字化、句読点除去(- と _ は残す)、空白は - に置換、日本語は残す。
    assert doc_toc.make_anchor("Hello, World!") == "hello-world"
    assert doc_toc.make_anchor("snake_case-name") == "snake_case-name"
    assert doc_toc.make_anchor("設計書: 目次(TOC)") == "設計書-目次toc"
    assert doc_toc.make_anchor("概要 と 方針") == "概要-と-方針"


def test_duplicate_anchors_get_numeric_suffix():
    text = "## 概要\n## 概要\n## 概要\n"
    anchors = [anchor for _, _, anchor in doc_toc.build_toc(text)]
    assert anchors == ["概要", "概要-1", "概要-2"]


def test_headings_inside_code_blocks_are_ignored():
    text = (
        "## 実体\n```markdown\n## 見本\n```\n~~~\n### 波線の中\n~~~\n### 後の見出し\n"
    )
    assert doc_toc.build_toc(text) == [
        (2, "実体", "実体"),
        (3, "後の見出し", "後の見出し"),
    ]


def test_check_passes_when_block_matches(tmp_path):
    body = "## 一\n### 二\n"
    expected = doc_toc.render_toc(doc_toc.build_toc(body))
    path = tmp_path / "doc.md"
    path.write_text(
        f"<!-- toc -->\n{expected}\n<!-- /toc -->\n\n{body}",
        encoding="utf-8",
    )
    assert doc_toc.main(["--check", str(path)]) == 0


def test_check_fails_when_block_is_stale(tmp_path):
    path = tmp_path / "doc.md"
    path.write_text(
        "<!-- toc -->\n- [古い](#古い)\n<!-- /toc -->\n\n## 新しい\n",
        encoding="utf-8",
    )
    assert doc_toc.main(["--check", str(path)]) == 1


def test_check_ignores_files_without_block(tmp_path):
    path = tmp_path / "doc.md"
    path.write_text("## 見出し\n", encoding="utf-8")
    assert doc_toc.main(["--check", str(path)]) == 0


def test_check_fails_when_end_marker_is_missing(tmp_path):
    path = tmp_path / "doc.md"
    path.write_text("<!-- toc -->\n- [一](#一)\n## 一\n", encoding="utf-8")
    assert doc_toc.main(["--check", str(path)]) == 1


def test_print_mode_outputs_toc(tmp_path, capsys):
    path = tmp_path / "doc.md"
    path.write_text("## 一\n### 二\n", encoding="utf-8")
    assert doc_toc.main([str(path)]) == 0
    assert capsys.readouterr().out == "- [一](#一)\n  - [二](#二)\n"
