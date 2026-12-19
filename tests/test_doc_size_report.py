"""文書サイズ一覧(tools/doc_size_report.py)の回帰テスト。"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import doc_size_report as report  # noqa: E402


def write(root, relative, text):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def test_collect_sorts_by_lines_desc_then_path(tmp_path):
    write(tmp_path, "doc/b.md", "1\n2\n")
    write(tmp_path, "doc/a.md", "1\n2\n")
    write(tmp_path, "doc/sub/c.md", "1\n2\n3\n")
    rows = report.collect(tmp_path)
    assert [row["path"] for row in rows] == ["doc/sub/c.md", "doc/a.md", "doc/b.md"]
    assert [row["lines"] for row in rows] == [3, 2, 2]


def test_collect_reports_bytes_and_unterminated_last_line(tmp_path):
    write(tmp_path, "doc/x.md", "あ\nb")
    (row,) = report.collect(tmp_path)
    assert row["lines"] == 2
    assert row["bytes"] == len("あ\nb".encode("utf-8"))


def test_collect_ignores_non_markdown_files(tmp_path):
    write(tmp_path, "doc/a.md", "x\n")
    write(tmp_path, "doc/a.txt", "x\n" * 10)
    write(tmp_path, "doc/image.png", "x\n" * 10)
    write(tmp_path, "outside.md", "x\n" * 10)
    rows = report.collect(tmp_path)
    assert [row["path"] for row in rows] == ["doc/a.md"]


def test_collect_without_doc_dir_returns_empty(tmp_path):
    assert report.collect(tmp_path) == []


def test_paths_are_relative_posix(tmp_path):
    write(tmp_path, "doc/jp/設計/決定.md", "x\n")
    (row,) = report.collect(tmp_path)
    assert row["path"] == "doc/jp/設計/決定.md"
    assert "\\" not in row["path"]
    assert not Path(row["path"]).is_absolute()


def test_select_top_and_min_lines(tmp_path):
    for index in range(1, 6):
        write(tmp_path, f"doc/f{index}.md", "x\n" * index)
    rows = report.collect(tmp_path)
    assert [row["lines"] for row in report.select(rows, min_lines=3)] == [5, 4, 3]
    assert [row["lines"] for row in report.select(rows, top=2)] == [5, 4]
    assert [row["lines"] for row in report.select(rows, top=2, min_lines=4)] == [5, 4]
    assert report.select(rows, min_lines=6) == []


def test_format_text_and_json(tmp_path):
    write(tmp_path, "doc/a.md", "x\nx\n")
    rows = report.collect(tmp_path)
    text = report.format_text(rows)
    assert text.splitlines()[0].split()[-1] == "path"
    assert "doc/a.md" in text.splitlines()[1]
    assert json.loads(report.format_json(rows)) == rows


def test_main_json_output(tmp_path, capsys):
    write(tmp_path, "doc/a.md", "x\n")
    write(tmp_path, "doc/b.md", "x\nx\n")
    assert (
        report.main(
            [
                "doc_size_report.py",
                "--root",
                str(tmp_path),
                "--format",
                "json",
                "--top",
                "1",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out) == [
        {"path": "doc/b.md", "lines": 2, "bytes": 4}
    ]


def test_repository_doc_dir_has_files():
    # 実リポジトリのdoc/を集計し、少なくとも1件あること。
    rows = report.collect(ROOT)
    assert len(rows) >= 1
    assert all(
        row["path"].startswith("doc/") and row["path"].endswith(".md") for row in rows
    )
