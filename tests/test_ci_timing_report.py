"""CI所要時間レポート(tools/ci_timing_report.py)の検査。

所要秒数の計算、降順と欠落時刻の末尾化、結論の受け渡し、CLIの text/json 出力と
不正入力の終了コードを確かめる。ネットワークには接続しない。
"""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "ci_timing_report.py"
SPEC = importlib.util.spec_from_file_location("ci_timing_report", SCRIPT)
report = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(report)

JOBS = [
    {
        "name": "short",
        "started_at": "2026-01-01T00:00:00Z",
        "completed_at": "2026-01-01T00:00:30Z",
        "conclusion": "success",
    },
    {
        "name": "long",
        "started_at": "2026-01-01T00:00:00Z",
        "completed_at": "2026-01-01T00:05:00Z",
        "conclusion": "failure",
    },
    {
        "name": "middle",
        "started_at": "2026-01-01T00:00:00Z",
        "completed_at": "2026-01-01T00:02:00Z",
        "conclusion": "success",
    },
]


# {"責務": "テスト用のジョブ一覧をJSONファイルに書き出す", "処理": ["dictをJSON文字列にする", "指定パスへUTF-8で書く"], "引数": ["path: 書き出し先のパス", "document: 書き出すdict"], "戻り値": ["なし"], "副作用": ["ファイルを作る"], "エラー": []}
def _write(path, document):
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")


def test_parse_duration_reads_z_suffix_as_utc():
    assert report.parse_duration("2026-01-01T00:00:00Z", "2026-01-01T00:01:30Z") == 90.0


def test_parse_duration_returns_none_when_timestamp_missing():
    assert report.parse_duration(None, "2026-01-01T00:00:00Z") is None
    assert report.parse_duration("2026-01-01T00:00:00Z", None) is None
    assert report.parse_duration("", "2026-01-01T00:00:00Z") is None


def test_summarize_sorts_by_seconds_descending():
    rows = report.summarize(JOBS)
    assert [row["name"] for row in rows] == ["long", "middle", "short"]
    assert [row["seconds"] for row in rows] == [300.0, 120.0, 30.0]


def test_summarize_places_missing_timestamps_last():
    jobs = [
        {
            "name": "pending",
            "started_at": None,
            "completed_at": None,
            "conclusion": None,
        },
        {
            "name": "fast",
            "started_at": "2026-01-01T00:00:00Z",
            "completed_at": "2026-01-01T00:00:01Z",
            "conclusion": "success",
        },
        {
            "name": "no-end",
            "started_at": "2026-01-01T00:00:00Z",
            "conclusion": "skipped",
        },
    ]
    rows = report.summarize(jobs)
    assert [row["name"] for row in rows] == ["fast", "pending", "no-end"]
    assert rows[1]["seconds"] is None
    assert rows[2]["seconds"] is None


def test_summarize_keeps_input_order_for_equal_seconds():
    jobs = [
        {
            "name": "b",
            "started_at": "2026-01-01T00:00:00Z",
            "completed_at": "2026-01-01T00:00:10Z",
        },
        {
            "name": "a",
            "started_at": "2026-01-01T00:00:00Z",
            "completed_at": "2026-01-01T00:00:10Z",
        },
    ]
    assert [row["name"] for row in report.summarize(jobs)] == ["b", "a"]


def test_summarize_passes_conclusion_through():
    rows = report.summarize(JOBS)
    by_name = {row["name"]: row["conclusion"] for row in rows}
    assert by_name == {"long": "failure", "middle": "success", "short": "success"}
    assert set(rows[0]) == {"name", "seconds", "conclusion"}


def test_summarize_keeps_null_conclusion():
    jobs = [
        {"name": "queued", "started_at": None, "completed_at": None, "conclusion": None}
    ]
    assert report.summarize(jobs) == [
        {"name": "queued", "seconds": None, "conclusion": None}
    ]


def test_format_text_shows_longest_total_last():
    text = report.format_text(report.summarize(JOBS))
    lines = text.splitlines()
    assert lines[0].strip().startswith("300.0s")
    assert "long" in lines[0] and "[failure]" in lines[0]
    assert lines[-1] == "最長ジョブの合計: 300.0s"


def test_format_text_marks_missing_seconds_as_na():
    jobs = [
        {
            "name": "pending",
            "started_at": None,
            "completed_at": None,
            "conclusion": None,
        }
    ]
    lines = report.format_text(report.summarize(jobs)).splitlines()
    assert "n/a" in lines[0]
    assert lines[-1] == "最長ジョブの合計: n/a"


def test_cli_text_output_from_tmp_file(tmp_path):
    path = tmp_path / "jobs.json"
    _write(path, {"jobs": JOBS})
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert lines[0].strip().startswith("300.0s")
    assert lines[-1] == "最長ジョブの合計: 300.0s"


def test_cli_json_output_from_tmp_file(tmp_path):
    path = tmp_path / "jobs.json"
    _write(path, {"jobs": JOBS})
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(path), "--format", "json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    document = json.loads(result.stdout)
    assert document["longest_seconds"] == 300.0
    assert [row["name"] for row in document["jobs"]] == ["long", "middle", "short"]
    assert document["jobs"][0]["conclusion"] == "failure"


def test_cli_returns_one_for_invalid_json(tmp_path):
    path = tmp_path / "broken.json"
    path.write_text("{not json", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert "入力を読めません" in result.stderr
