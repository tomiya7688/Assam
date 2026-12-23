"""命令密度の報告(density_report と assam core density)のテスト。"""

import json
import subprocess
import sys
from pathlib import Path

from assam.core_density import density_report

ROOT = Path(__file__).resolve().parents[1]


# {"責務": "テスト用の最小のCore v1実行ケースをディレクトリに書く", "処理": ["ケースのJSONを組み立てる", "ファイルへ書く"], "引数": ["directory: 書き込み先のディレクトリ", "case_id: ケースid", "text: Core v1のソース"], "戻り値": [], "副作用": ["ファイルを書く"], "エラー": []}
def _write_case(directory: Path, case_id: str, text: str) -> None:
    data = {
        "schema_version": 1,
        "id": case_id,
        "category": "execution",
        "profile": {"name": "core", "version": "1"},
        "source": {"text": text},
        "environment": {"memory_bytes": 4096, "max_steps": 1000},
        "expect": {"status": "halted"},
    }
    (directory / f"{case_id}.json").write_text(
        json.dumps(data, ensure_ascii=False), encoding="utf-8"
    )


def test_density_counts_instructions_and_memory(tmp_path):
    # 命令3つ・r0基底のst64で終端は4000+8=4008バイト。命令あたりは4008/3=1336.0バイト。
    _write_case(
        tmp_path, "density-has-instructions", "const r1, 7\nst64 r1, r0, 4000\nhalt\n"
    )
    rows = density_report(tmp_path)
    assert rows == [
        {
            "case": "density-has-instructions",
            "instructions": 3,
            "memory_bytes": 4008,
            "bytes_per_instruction": 1336.0,
        }
    ]

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "assam.cli",
            "core",
            "density",
            str(tmp_path),
            "--format",
            "json",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout) == rows


def test_density_zero_instructions_gives_null(tmp_path):
    # 命令0のケースは0で割らず、bytes_per_instructionをnull(None)にする。
    _write_case(tmp_path, "density-empty", "")
    rows = density_report(tmp_path)
    assert rows == [
        {
            "case": "density-empty",
            "instructions": 0,
            "memory_bytes": 0,
            "bytes_per_instruction": None,
        }
    ]
