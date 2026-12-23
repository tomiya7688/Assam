"""Core v1 textの複雑度（assam/core_complexity.py と `assam core complexity`）のテスト。"""

import json
import os
import subprocess
import sys
from pathlib import Path

from assam import core_complexity

ROOT = Path(__file__).resolve().parents[1]

# 分岐（brz・jal）を含む小さなプログラム。命令は7件、分岐は2件、jumpは jal の1件。
WITH_BRANCH = (
    "entry:\n    const r1, 3\n    const r2, 1\n    const r3, -1\n"
    "loop:\n    brz r1, done\n    add r1, r1, r3\n    jal r31, loop\n"
    "done:\n    halt\n"
)

# 分岐を含まない小さなプログラム。命令は3件、分岐とjumpは0件。
WITHOUT_BRANCH = "const r1, 1\nadd r1, r1, r1\nhalt\n"


# {
#   "責務": "assam core complexityをサブプロセスで実行し、結果を返すテスト用ヘルパー",
#   "処理": "PYTHONUTF8=1 と PYTHONIOENCODING=utf-8 を子プロセスの環境に加えて実行する",
#   "引数": {"args": "`core complexity` 以降に渡す引数（可変長）"},
#   "戻り値": "subprocess.CompletedProcess[str]（stdoutはUTF-8としてデコード済み）"
# }
def cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "assam.cli", "core", "complexity", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
    )


def test_program_with_branch_counts_branches_and_jumps():
    assert core_complexity.complexity_report(WITH_BRANCH) == {
        "instructions": 7,
        "branches": 2,
        "jumps": 1,
    }


def test_program_without_branch_has_zero_branches_and_jumps():
    assert core_complexity.complexity_report(WITHOUT_BRANCH) == {
        "instructions": 3,
        "branches": 0,
        "jumps": 0,
    }


def test_cli_json_matches_function_result(tmp_path):
    path = tmp_path / "branch.s"
    path.write_text(WITH_BRANCH, encoding="utf-8")
    completed = cli(str(path), "--format", "json")
    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout) == core_complexity.complexity_report(
        WITH_BRANCH
    )


def test_cli_text_is_one_line_matching_function_result(tmp_path):
    path = tmp_path / "plain.s"
    path.write_text(WITHOUT_BRANCH, encoding="utf-8")
    completed = cli(str(path))
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout == "instructions=3 branches=0 jumps=0\n"
