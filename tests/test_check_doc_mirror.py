"""日英文書の対応検査(tools/check_doc_mirror.py)の回帰テスト。"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import check_doc_mirror as mirror  # noqa: E402


def test_repository_docs_are_mirrored():
    # 実リポジトリの日英文書が対応検査を通ること(CIと同じ検査)。
    assert mirror.main(["check_doc_mirror.py", str(ROOT)]) == 0


def write(root, relative, text):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_decision_ids_must_match(tmp_path):
    write(tmp_path, "jp.md", "| PRO-01 | a |\n| PRO-02 | b |\n")
    write(tmp_path, "en.md", "| PRO-01 | a |\n")
    problems = mirror.check_pair(tmp_path, "jp.md", "en.md", "decision")
    assert len(problems) == 1 and "PRO-02" in problems[0]


def test_design_heading_counts_must_match(tmp_path):
    write(tmp_path, "jp.md", "# t\n\n## a\n\n## b\n")
    write(tmp_path, "en.md", "# t\n\n## a\n")
    problems = mirror.check_pair(tmp_path, "jp.md", "en.md", "design")
    assert len(problems) == 1 and "見出し数" in problems[0]


def test_broken_relative_link_is_reported(tmp_path):
    write(tmp_path, "jp.md", "[x](missing.md) [y](https://example.com) [z](#a)\n")
    write(tmp_path, "en.md", "[ok](jp.md#frag)\n")
    problems = mirror.check_pair(tmp_path, "jp.md", "en.md", "doc")
    assert len(problems) == 1 and "missing.md" in problems[0]


def test_missing_file_is_reported_not_raised(tmp_path):
    write(tmp_path, "jp.md", "# t\n")
    problems = mirror.check_pair(tmp_path, "jp.md", "en.md", "doc")
    assert problems and "存在しないファイル" in problems[0]


@pytest.mark.parametrize("text", ["", "no headings at all\n"])
def test_heading_counts_empty_document(text):
    assert mirror.heading_counts(text) == {}
