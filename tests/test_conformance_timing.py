"""conformanceケースの実行時間報告（time_cases と CLI）の検査。時間の数値そのものは比べない。"""

from __future__ import annotations

import shutil
from pathlib import Path

from assam.cli import main
from assam.conformance_case import ConformanceCase
from assam.conformance_timing import time_cases

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "examples" / "conformance" / "cases"
TWO_CASES = ("core1-add-0.json", "core1-add-1.json")


# {"責務": "2件のケースを一時ディレクトリへ複写する", "処理": ["既存のケースファイルを複写"], "引数": ["directory: 複写先"], "戻り値": ["ケースidの集合"], "副作用": ["ファイルを書く"], "エラー": []}
def _two_case_dir(directory: Path) -> set[str]:
    ids = set()
    for name in TWO_CASES:
        shutil.copy(CASES / name, directory / name)
        ids.add(ConformanceCase.load(CASES / name).id)
    return ids


def test_time_cases_returns_both_cases_slowest_first(tmp_path):
    ids = _two_case_dir(tmp_path)
    report = time_cases(tmp_path, top=10)
    assert len(report) == 2
    assert {item["case"] for item in report} == ids
    seconds = [item["seconds"] for item in report]
    # 遅い順(降順)であること
    assert seconds == sorted(seconds, reverse=True)


def test_time_cases_top_limits_the_count(tmp_path):
    _two_case_dir(tmp_path)
    assert len(time_cases(tmp_path, top=1)) == 1


def test_cli_timing_prints_one_line_per_case(tmp_path, capsys):
    ids = _two_case_dir(tmp_path)
    assert main(["conformance", "timing", str(tmp_path)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 2
    assert {line.split(" ", 1)[1] for line in lines} == ids
