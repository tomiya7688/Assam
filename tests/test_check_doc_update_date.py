"""文書の更新日と最終コミット日の比較(tools/check_doc_update_date.py)の回帰テスト。"""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import check_doc_update_date as update_date  # noqa: E402

COMMIT_DATE = "2026-03-10T09:00:00+09:00"


def git(repo, *args, date=COMMIT_DATE):
    env = dict(os.environ)
    env["GIT_AUTHOR_DATE"] = date
    env["GIT_COMMITTER_DATE"] = date
    env["GIT_AUTHOR_NAME"] = "test"
    env["GIT_AUTHOR_EMAIL"] = "test@example.invalid"
    env["GIT_COMMITTER_NAME"] = "test"
    env["GIT_COMMITTER_EMAIL"] = "test@example.invalid"
    subprocess.run(
        ["git", "-C", str(repo), *args], env=env, check=True, capture_output=True
    )


def commit_doc(repo, relative, text, date=COMMIT_DATE):
    path = repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    git(repo, "add", relative, date=date)
    git(repo, "commit", "-q", "-m", f"add {relative}", date=date)


def init_repo(tmp_path):
    git(tmp_path, "init", "-q")
    return tmp_path


def test_matching_date_is_not_reported(tmp_path, capsys):
    repo = init_repo(tmp_path)
    commit_doc(repo, "doc/a.md", "# A\n\n更新日: 2026-03-10\n")
    assert update_date.run_check(repo) == 0
    out = capsys.readouterr().out
    assert "DIFF" not in out
    assert "ok files=1 checked=1 diff=0" in out


def test_mismatched_date_is_reported_and_exit_is_zero(tmp_path, capsys):
    repo = init_repo(tmp_path)
    commit_doc(repo, "doc/b.md", "# B\n\n更新日: 2025-01-01\n")
    assert update_date.main(["check_doc_update_date.py", str(repo)]) == 0
    out = capsys.readouterr().out
    assert "DIFF doc/b.md 記載=2025-01-01 最終更新=2026-03-10" in out
    assert "ok files=1 checked=1 diff=1" in out


def test_document_without_recorded_date_is_skipped(tmp_path, capsys):
    repo = init_repo(tmp_path)
    commit_doc(repo, "doc/c.md", "# C\n\n本文のみ\n")
    assert update_date.run_check(repo) == 0
    out = capsys.readouterr().out
    assert "DIFF" not in out
    assert "ok files=1 checked=0 diff=0" in out


def test_no_target_documents_reports_skip(tmp_path, capsys):
    assert update_date.main(["check_doc_update_date.py", str(tmp_path)]) == 0
    assert "skip" in capsys.readouterr().out
