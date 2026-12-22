"""PR本文の見出し検査(tools/check_pr_body.py)の回帰テスト。"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import check_pr_body as checker  # noqa: E402

TEMPLATE = """## Summary

<!-- What changed and why. One feature per PR. -->

## Verification

<!-- Commands run and results. -->

## Checklist

- [ ] item
"""


def write(root, relative, text):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_repository_template_headings_are_found():
    # 実リポジトリのPRテンプレートから見出しを取り出せること。
    headings = checker.template_headings(
        (ROOT / ".github" / "pull_request_template.md").read_text(encoding="utf-8")
    )
    assert "## Summary" in headings and "## Verification" in headings


def test_body_with_all_headings_passes(tmp_path):
    write(tmp_path, ".github/pull_request_template.md", TEMPLATE)
    write(
        tmp_path, "body.md", "## Summary\n\ntext\n\n## Verification\n\n## Checklist\n"
    )
    assert (
        checker.main(["check_pr_body.py", str(tmp_path / "body.md"), str(tmp_path)])
        == 0
    )


def test_missing_heading_fails_and_is_reported(tmp_path, capsys):
    write(tmp_path, ".github/pull_request_template.md", TEMPLATE)
    write(tmp_path, "body.md", "## Summary\n\n## Checklist\n")
    code = checker.main(["check_pr_body.py", str(tmp_path / "body.md"), str(tmp_path)])
    assert code == 1
    assert "FAIL missing: ## Verification" in capsys.readouterr().out


def test_heading_order_does_not_matter(tmp_path, capsys):
    write(tmp_path, ".github/pull_request_template.md", TEMPLATE)
    write(tmp_path, "body.md", "## Checklist\n\n## Verification\n\n## Summary\n")
    code = checker.main(["check_pr_body.py", str(tmp_path / "body.md"), str(tmp_path)])
    assert code == 0
    assert "ok headings=3" in capsys.readouterr().out


def test_missing_template_is_skipped(tmp_path, capsys):
    write(tmp_path, "body.md", "no headings at all\n")
    code = checker.main(["check_pr_body.py", str(tmp_path / "body.md"), str(tmp_path)])
    assert code == 0
    assert "skip no template" in capsys.readouterr().out


def test_template_in_alternative_location_is_used(tmp_path):
    write(tmp_path, "docs/PULL_REQUEST_TEMPLATE.md", "## Only\n")
    assert (
        checker.find_template(tmp_path)
        == tmp_path / "docs" / "PULL_REQUEST_TEMPLATE.md"
    )
    write(tmp_path, "body.md", "## Only\n")
    assert (
        checker.main(["check_pr_body.py", str(tmp_path / "body.md"), str(tmp_path)])
        == 0
    )


def test_instruction_lines_in_template_are_not_headings():
    # 見出し以外(指示文・コメント・チェックボックス)は見出しとして数えない。
    headings = checker.template_headings(
        "Write the summary.\n<!-- x -->\n- [ ] a\n## Real\n"
    )
    assert headings == ["## Real"]
