"""conformanceケース集の開発者向け操作（assam/conformance_tools.py と `assam conformance`）のテスト。"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from assam import conformance_tools as tools
from assam.conformance_case import ConformanceCase

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "examples" / "conformance" / "cases"
TEXT = "    const r1, 5\n    halt\n"


def cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "assam.cli", "conformance", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )


@pytest.fixture(scope="module")
def cases():
    return tools.load_dir(CASES)


def test_shipped_corpus_loads_and_has_unique_ids():
    assert tools.validate(CASES) == []


def test_list_filters_by_category_and_profile(cases):
    parse_rows = tools.list_cases(cases, category="parse")
    assert parse_rows and all(row["category"] == "parse" for row in parse_rows)
    full_rows = tools.list_cases(cases, profile="full")
    assert full_rows and all(row["profile"] == "full" for row in full_rows)


def test_show_finds_a_case_by_id_or_file_name(cases):
    first = tools.list_cases(cases)[0]
    assert tools.show(cases, first["id"])["id"] == first["id"]
    assert tools.show(cases, first["file"])["id"] == first["id"]
    with pytest.raises(KeyError):
        tools.show(cases, "no-such-case")


def test_stats_counts_add_up(cases):
    counts = tools.stats(cases)
    assert counts["total"] == len(cases)
    assert sum(counts["by_category"].values()) == counts["total"]
    assert sum(counts["by_expected"].values()) == counts["total"]


def test_new_execution_case_fills_the_observation_and_is_checkable(tmp_path):
    data = tools.new_case("tmp.case", TEXT)
    assert data["expect"]["status"] == "halted"
    assert data["expect"]["registers"][1] == "5"
    path = tmp_path / tools.file_name_for("tmp.case")
    tools.write_case(path, data)
    assert ConformanceCase.load(path).id == "tmp.case"


def test_new_parse_case_records_acceptance_and_diagnostics():
    accepted = tools.new_case("p.ok", TEXT, category="parse")
    assert accepted["expect"]["accepted"] is True
    rejected = tools.new_case(
        "p.bad", "beq r1, r2, x\nx:\n    halt\n", category="parse"
    )
    assert rejected["expect"]["accepted"] is False
    assert rejected["expect"]["diagnostics"][0]["code"] == "core.syntax.unknown_opcode"


def test_new_case_rejects_an_empty_id_and_unknown_category():
    with pytest.raises(ValueError):
        tools.new_case("", TEXT)
    with pytest.raises(ValueError):
        tools.new_case("x", TEXT, category="other")


def test_file_name_is_safe_and_nonempty():
    assert tools.file_name_for("Full.Branch/One") == "full.branch-one.json"
    with pytest.raises(ValueError):
        tools.file_name_for("///")


def test_diff_of_a_passing_case_is_empty(cases):
    passed, text = tools.diff_case(cases[0])
    assert passed and text == ""


def test_run_selected_filters_and_reports_only_failures(cases):
    report = tools.run_selected(cases, substring="branch")
    assert report["total"] == len([c for c in cases if "branch" in c.id])
    assert report["failed"] == 0
    assert (
        tools.run_selected(cases, substring="branch", only_failed=True)["results"] == []
    )


def test_duplicate_sources_ignore_whitespace(tmp_path):
    for name, text in (("a", "halt\n"), ("b", "halt   \n")):
        tools.write_case(tmp_path / f"{name}.json", tools.new_case(name, text))
    assert tools.duplicate_sources(tools.load_dir(tmp_path)) == [["a", "b"]]


def test_basis_coverage_reports_used_and_unused(cases):
    coverage = tools.basis_coverage(cases)
    assert "halt" in coverage["used"]
    assert len(coverage["used"]) + len(coverage["unused"]) == 29


def test_export_markdown_has_one_row_per_case(cases):
    rows = tools.export_markdown(cases).splitlines()
    assert len(rows) == 2 + len(cases)


def test_cli_list_and_validate_and_stats():
    listed = json.loads(cli("list", "--category", "parse").stdout)
    assert listed and all(row["category"] == "parse" for row in listed)
    assert cli("validate").returncode == 0
    assert json.loads(cli("stats").stdout)["total"] > 0


def test_cli_new_writes_into_a_directory(tmp_path):
    source = tmp_path / "prog.core"
    source.write_text(TEXT, encoding="utf-8")
    result = cli("new", "cli.made", str(source), "--cases", str(tmp_path), "--write")
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "cli.made.json").is_file()
    assert cli("validate", "--cases", str(tmp_path)).returncode == 0


def test_cli_diff_of_missing_key_is_an_error():
    assert cli("diff", "no-such-case").returncode == 2
