"""Core v1 textの分岐の飛び幅（assam/core_label_distance.py と `assam core label-distance`）のテスト。"""

import json
import os
import subprocess
import sys
from pathlib import Path

from assam import core_label_distance

ROOT = Path(__file__).resolve().parents[1]

# 近い分岐（pc0 → pc2、距離2）と遠い分岐（pc1 → pc6、距離5）を含む。
NEAR_AND_FAR = (
    "    brz r1, near\n"
    "    brnz r1, far\n"
    "near:\n"
    "    const r2, 1\n"
    "    const r2, 2\n"
    "    const r2, 3\n"
    "    const r2, 4\n"
    "far:\n"
    "    halt\n"
)

# 定義のないlabelへの分岐（pc0、距離はnull）と、解決できる分岐（pc1 → pc2、距離1）を含む。
UNRESOLVED = "    brz r1, missing\n    jal r31, here\nhere:\n    halt\n"


# {
#   "責務": "assam core label-distanceをサブプロセスで実行し、完了したプロセスを返すテスト用ヘルパー",
#   "処理": "PYTHONUTF8=1 と PYTHONIOENCODING=utf-8 を子プロセスの環境に加えて実行する",
#   "引数": {"args": "`core label-distance` 以降に渡す引数（可変長）"},
#   "戻り値": "subprocess.CompletedProcess[str]（stdoutはUTF-8としてデコード済み）"
# }
def cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "assam.cli", "core", "label-distance", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
    )


def test_near_and_far_branches_have_signed_distances_and_farthest_first():
    rows = core_label_distance.label_distances(NEAR_AND_FAR)
    assert rows == [
        {"from_pc": 0, "to_label": "near", "distance": 2},
        {"from_pc": 1, "to_label": "far", "distance": 5},
    ]
    top = core_label_distance.farthest(rows, 1)
    assert top == [{"from_pc": 1, "to_label": "far", "distance": 5}]


def test_unresolved_label_has_null_distance_and_resolved_one_is_kept():
    rows = core_label_distance.label_distances(UNRESOLVED)
    assert rows == [
        {"from_pc": 0, "to_label": "missing", "distance": None},
        {"from_pc": 1, "to_label": "here", "distance": 1},
    ]
    # 解決できたものは解決できないものより前に並ぶ
    ordered = core_label_distance.farthest(rows, 10)
    assert [row["to_label"] for row in ordered] == ["here", "missing"]


def test_cli_json_runs_on_example_program():
    path = ROOT / "examples" / "sum.core-v1.assam"
    completed = cli(str(path), "--format", "json")
    assert completed.returncode == 0, completed.stderr
    assert isinstance(json.loads(completed.stdout), list)
