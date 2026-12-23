"""Core v1 textの未使用label（assam/core_unused_label.py と `assam core unused-labels`）のテスト。"""

import os
import subprocess
import sys
from pathlib import Path

from assam import core_unused_label

ROOT = Path(__file__).resolve().parents[1]


# {
#   "責務": "assam core unused-labelsをサブプロセスで実行し、完了したプロセスを返すテスト用ヘルパー",
#   "処理": "PYTHONUTF8=1 と PYTHONIOENCODING=utf-8 を子プロセスの環境に加えて実行する",
#   "引数": {"args": "`core unused-labels` 以降に渡す引数（可変長）"},
#   "戻り値": "subprocess.CompletedProcess[str]（stdoutはUTF-8としてデコード済み）"
# }
def cli(*args):
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    return subprocess.run(
        [sys.executable, "-m", "assam.cli", "core", "unused-labels", *args],
        cwd=ROOT,
        capture_output=True,
        env=env,
        text=True,
        encoding="utf-8",
    )


# 未使用label dead を1つ含む（命令indexは1）。
UNUSED = "    const r1, 1\ndead:\n    halt\n"


def test_unused_label_is_listed_by_function_and_cli(tmp_path):
    assert core_unused_label.find_unused_labels(UNUSED) == ["dead"]
    path = tmp_path / "unused.assam"
    path.write_text(UNUSED, encoding="utf-8")
    result = cli(str(path))
    assert result.returncode == 0
    assert result.stdout == "dead\n"


def test_referenced_labels_are_kept_and_nothing_is_printed_when_clean(tmp_path):
    # brz と jal の参照先は残し、参照のないlabelの後ろでも参照先は未使用にしない。
    text = (
        "    brz r1, near\n"
        "    jal r31, far\n"
        "    halt\n"
        "near:\n"
        "    const r2, 1\n"
        "far:\n"
        "    halt\n"
    )
    assert core_unused_label.find_unused_labels(text) == []
    path = tmp_path / "clean.assam"
    path.write_text(text, encoding="utf-8")
    result = cli(str(path))
    assert result.returncode == 0
    assert result.stdout == ""


def test_first_label_is_kept_as_entry():
    # 先頭（命令index 0）のlabelは参照がなくてもエントリとして残す。
    text = "entry:\n    const r1, 1\n    halt\n"
    assert core_unused_label.find_unused_labels(text) == []
    assert core_unused_label.strip_unused_labels(text) == text


def test_strip_removes_only_the_unused_label_line(tmp_path):
    # 未使用labelの行だけを除き、他の行と改行は変えない。
    text = "entry:\n    const r1, 1\ndead:\n    halt\n"
    expected = "entry:\n    const r1, 1\n    halt\n"
    assert core_unused_label.strip_unused_labels(text) == expected
    path = tmp_path / "strip.assam"
    path.write_text(text, encoding="utf-8")
    result = cli(str(path), "--strip")
    assert result.returncode == 0
    assert result.stdout == expected
