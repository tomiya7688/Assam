"""リポジトリ規則の検査（tools/repo_checks.py）のテスト。"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import repo_checks  # noqa: E402


def test_trailer_none_is_reported_and_real_author_is_not():
    assert repo_checks.trailer_problems("msg\n\nCo-Authored-By: none\n") != []
    ok = "msg\n\nCo-Authored-By: Claude Haiku 5.5 <noreply@anthropic.com>\n"
    assert repo_checks.trailer_problems(ok) == []


def test_trailer_without_an_author_name_is_reported():
    assert repo_checks.trailer_problems("msg\n\nCo-Authored-By: -\n") != []


@pytest.mark.parametrize(
    "name, ok",
    [
        ("feat/core-x", True),
        ("fix/a.b", True),
        ("docs/readme", True),
        ("chore/ci", True),
        ("claude/setup-x", True),
        ("main-old", False),
        ("feature/x", False),
        ("feat/", False),
    ],
)
def test_branch_names(name, ok):
    assert repo_checks.branch_ok(name) is ok


def test_secret_patterns_find_key_like_strings_with_line_numbers():
    # 検査対象の文字列を連結して作る（このファイル自体が秘密情報として検出されないように）
    marker = "-----BEGIN " + "PRIVATE KEY-----"
    text = "ok\nkey = AKIA" + "A" * 16 + "\n" + marker + "\n"
    hits = repo_checks.secret_hits(text)
    assert ("AWS access key", 2) in hits
    assert ("private key block", 3) in hits
    assert repo_checks.secret_hits("nothing here\n") == []


def test_decision_problems_detect_duplicates_and_gaps():
    text = "| PRO-01 | a |\n| PRO-02 | b |\n| PRO-02 | c |\n| PRO-04 | d |\n"
    problems = repo_checks.decision_problems(text)
    assert any("duplicate" in p for p in problems)
    assert any("missing: [3]" in p for p in problems)
    assert repo_checks.decision_problems("| PRO-01 | a |\n| PRO-02 | b |\n") == []


def test_stale_references_ignore_planned_items(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "real.py").write_text("", encoding="utf-8")
    text = (
        "see `tests/real.py` and `tests/gone.py`\nplanned `tests/future.py`（予定）\n"
    )
    assert repo_checks.stale_references(text, tmp_path) == ["tests/gone.py"]


def test_real_repository_has_no_secrets_or_bad_decision_ids():
    decisions = (ROOT / "doc/en/design/decision-log.md").read_text(encoding="utf-8")
    assert repo_checks.decision_problems(decisions) == []
    assert repo_checks.main(["repo_checks.py", "secrets"]) == 0
