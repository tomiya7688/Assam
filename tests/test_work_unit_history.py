import importlib.util
import json
import sys
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools" / "work_unit_history.py"
spec = importlib.util.spec_from_file_location("work_unit_history", TOOL)
tool = importlib.util.module_from_spec(spec)
sys.modules["work_unit_history"] = tool
spec.loader.exec_module(tool)

HASH_A = "a" * 40
HASH_B = "b" * 40
HASH_C = "c" * 40
HASH_D = "d" * 40

# 同じ PR 番号のコミット、PR の無いコミット、バイナリ差分を含む git log 風の入力
GROUPING_LOG = f"""{HASH_A}\tPR-2 機能の続き (#12)
10\t2\tsrc/a.py
3\t0\ttests/test_a.py

{HASH_B}\t修正のみ
1\t1\tREADME.md

{HASH_C}\t機能 (#7)
100\t20\tsrc/b.py

{HASH_D}\t続き (#12)
5\t5\tsrc/a2.py
"""

# バイナリ差分（numstat で '-'）は 0 行として数える
BINARY_LOG = f"""{HASH_A}\t画像追加 (#3)
-\t-\tdocs/logo.png
4\t1\tsrc/c.py
"""

# 件名に PR 番号が無い、または空の履歴
EMPTY_LOG = ""


# {"責務": "テスト用に単位一覧から PR 番号の列を取り出す", "処理": ["pr 項目だけを集める"], "引数": ["units: parse_numstat の戻り値"], "戻り値": ["pr の値のリスト"]}
def _prs(units):
    return [unit["pr"] for unit in units]


def test_commits_group_by_pr_number_and_sort():
    units = tool.parse_numstat(GROUPING_LOG)
    # PR 番号の昇順、PR の無いコミットの単位は最後
    assert _prs(units) == [7, 12, "no-pr"]


def test_totals_sum_added_and_deleted_per_unit():
    units = {unit["pr"]: unit for unit in tool.parse_numstat(GROUPING_LOG)}
    assert units[7]["added"] == 100
    assert units[7]["deleted"] == 20
    assert units[7]["total"] == 120
    # #12 は 2 コミット分を合算する
    assert units[12]["added"] == 10 + 3 + 5
    assert units[12]["deleted"] == 2 + 0 + 5
    assert units[12]["total"] == 25
    assert units["no-pr"]["subject"] == "修正のみ"
    assert units["no-pr"]["total"] == 2


def test_subject_is_taken_from_first_commit_of_unit():
    units = {unit["pr"]: unit for unit in tool.parse_numstat(GROUPING_LOG)}
    assert units[12]["subject"] == "PR-2 機能の続き (#12)"


def test_binary_numstat_entries_count_as_zero():
    units = tool.parse_numstat(BINARY_LOG)
    assert len(units) == 1
    assert units[0]["pr"] == 3
    assert units[0]["added"] == 4
    assert units[0]["deleted"] == 1
    assert units[0]["total"] == 5


def test_empty_input_returns_no_units():
    assert tool.parse_numstat(EMPTY_LOG) == []


def test_commit_without_numstat_lines_still_forms_unit():
    text = f"{HASH_A}\t空のコミット (#9)\n"
    units = tool.parse_numstat(text)
    assert units == [
        {"pr": 9, "subject": "空のコミット (#9)", "added": 0, "deleted": 0, "total": 0}
    ]


def test_target_note_reports_reached_and_shortfall():
    units = tool.parse_numstat(GROUPING_LOG)
    annotated = {unit["pr"]: unit for unit in tool.annotate(units, 100)}
    assert annotated[7]["reached"] is True
    assert annotated[7]["note"] == "目安 100 行に到達"
    assert annotated[12]["reached"] is False
    assert annotated[12]["note"] == "目安 100 行に 75 行不足"


def test_format_text_lists_units_with_target_note():
    text = tool.format_text(tool.parse_numstat(GROUPING_LOG), target=5000)
    lines = text.splitlines()
    assert len(lines) == 3
    assert lines[0].startswith("#7: 合計 120 行")
    assert "目安 5000 行に 4880 行不足" in lines[0]
    assert lines[2].startswith("no-pr: 合計 2 行")


def test_main_json_output_includes_reached_and_note(tmp_path, capsys):
    log_file = tmp_path / "log.txt"
    log_file.write_text(GROUPING_LOG, encoding="utf-8")
    code = tool.main(
        [
            "work_unit_history.py",
            "--log-file",
            str(log_file),
            "--format",
            "json",
            "--target",
            "120",
        ]
    )
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert [entry["pr"] for entry in data] == [7, 12, "no-pr"]
    assert data[0]["reached"] is True
    assert data[0]["note"] == "目安 120 行に到達"
    assert data[1]["reached"] is False


def test_main_text_output_uses_log_file(tmp_path, capsys):
    log_file = tmp_path / "log.txt"
    log_file.write_text(BINARY_LOG, encoding="utf-8")
    assert tool.main(["work_unit_history.py", "--log-file", str(log_file)]) == 0
    out = capsys.readouterr().out
    assert out.startswith("#3: 合計 5 行")
