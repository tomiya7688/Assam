"""依存と uses: の固定検査(tools/check_pinned_deps.py)の回帰テスト。"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import check_pinned_deps as pinned  # noqa: E402

SHA = "3d3c42e5aac5ba805825da76410c181273ba90b1"


def test_pinned_requirements_are_ok():
    text = "pytest==8.3.2\nruff===0.15.22  # dev tool\nrich[jupyter]==13.7.1 ; python_version >= '3.10'\n"
    assert pinned.check_text("requirements.txt", text) == []


def test_unpinned_requirement_is_reported_with_line():
    text = "pytest==8.3.2\njsonschema>=4\n"
    problems = pinned.check_text("requirements-dev.txt", text)
    assert len(problems) == 1
    assert problems[0].startswith("requirements-dev.txt:2 ")
    assert "jsonschema" in problems[0]


def test_requirement_without_version_is_reported():
    problems = pinned.check_text("requirements.txt", "keystone-engine\n")
    assert len(problems) == 1 and "keystone-engine" in problems[0]


def test_comment_and_option_lines_are_ignored():
    text = (
        "# jsonschema>=4 はコメントなので対象外\n"
        "   # pytest\n"
        "-r base.txt\n"
        "--index-url https://example.invalid/simple\n"
        "-e ./local_pkg\n"
        "unicorn==2.1.4 \\\n"
        "    --hash=sha256:0000000000000000000000000000000000000000000000000000000000000000\n"
    )
    assert pinned.check_text("requirements.txt", text) == []


def test_local_direct_reference_is_ignored():
    assert pinned.check_text("requirements.txt", "mypkg @ ./packages/mypkg\n") == []


def test_direct_git_reference_needs_sha_or_tag():
    good = f"pkg @ git+https://example.invalid/org/pkg.git@{SHA}\n"
    tagged = "pkg @ git+https://example.invalid/org/pkg.git@v1.2.3\n"
    branch = "pkg @ git+https://example.invalid/org/pkg.git@main\n"
    assert pinned.check_text("requirements.txt", good) == []
    assert pinned.check_text("requirements.txt", tagged) == []
    problems = pinned.check_text("requirements.txt", branch)
    assert len(problems) == 1 and "main" in problems[0]


def test_pyproject_dependency_arrays_are_checked():
    text = (
        "[build-system]\n"
        'requires = ["setuptools>=61"]\n'
        "[project]\n"
        'dependencies = [\n    "numpy==2.0.1",  # 固定済み\n    "requests>=2",\n]\n'
        "[project.optional-dependencies]\n"
        'dev = ["pytest", "ruff==0.15.22"]\n'
        "[tool.pytest.ini_options]\n"
        'addopts = ["-q"]\n'
    )
    problems = pinned.check_text("pyproject.toml", text)
    assert len(problems) == 2
    assert problems[0].startswith("pyproject.toml:6 ") and "requests" in problems[0]
    assert problems[1].startswith("pyproject.toml:9 ") and "pytest" in problems[1]


def test_workflow_uses_with_sha_and_exact_tag_is_ok():
    text = (
        "jobs:\n"
        "  build:\n"
        "    steps:\n"
        f"      - uses: actions/checkout@{SHA} # v7.0.1\n"
        "      - uses: actions/setup-python@v5.4.0\n"
        "      - uses: ./.github/actions/local\n"
    )
    assert pinned.check_text(".github/workflows/release.yml", text) == []


def test_workflow_uses_with_branch_ref_is_reported():
    text = (
        "steps:\n"
        "  - uses: actions/checkout@main\n"
        "  - uses: actions/setup-python@v5\n"
        "  # - uses: actions/cache@main\n"
    )
    problems = pinned.check_text(".github/workflows/ci.yml", text)
    assert len(problems) == 2
    assert (
        problems[0].startswith(".github/workflows/ci.yml:2 ") and "main" in problems[0]
    )
    assert problems[1].startswith(".github/workflows/ci.yml:3 ") and "v5" in problems[1]


def test_workflow_comment_lines_are_not_checked():
    text = "# uses: actions/checkout@main\n# - uses: actions/cache@v4\n"
    assert pinned.check_text(".github/workflows/ci.yml", text) == []


def test_unknown_file_kind_has_no_items():
    assert pinned.check_text("README.md", "pytest>=1\n") == []


def test_main_reports_and_counts_on_temporary_repo(tmp_path, capsys):
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    (tmp_path / ".github" / "workflows" / "ci.yml").write_text(
        "steps:\n  - uses: actions/checkout@main\n", encoding="utf-8"
    )
    (tmp_path / "requirements.txt").write_text("pytest==8.3.2\n", encoding="utf-8")
    assert pinned.main([str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "FAIL .github/workflows/ci.yml:2 " in out

    (tmp_path / ".github" / "workflows" / "ci.yml").write_text(
        f"steps:\n  - uses: actions/checkout@{SHA}\n", encoding="utf-8"
    )
    assert pinned.main([str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert out.strip() == "ok files=2 requirements=1 pyproject=0 uses=1"
