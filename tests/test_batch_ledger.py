"""並列バッチの台帳ツールと停止時フックを、子プロセスとして実行して確かめるテスト。

台帳はすべて tmp_path の下に作り、実リポジトリの .claude/batch/ledger.json は書き換えない。
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "batch_ledger.py"
HOOK = ROOT / ".claude" / "hooks" / "batch_stop_guard.py"


# {
#   "責務": "テスト用の台帳ファイルを書く",
#   "処理": ["親フォルダを作る", "in_progress と candidates_remaining を JSON で書く"],
#   "引数": {"path": "台帳ファイルのパス", "items": "in_progress の項目リスト", "candidates": "candidates_remaining の値"},
#   "戻り値": "なし",
#   "副作用": "指定パスにファイルを作る"
# }
def write_ledger(path, items, candidates=True):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {"in_progress": items, "candidates_remaining": candidates},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


# {
#   "責務": "テスト用の作業項目を作る",
#   "処理": ["id が重複しない項目を n 件作る"],
#   "引数": {"n": "件数", "kind": "作業の種類"},
#   "戻り値": {"items": "作業項目のリスト"}
# }
def make_items(n, kind="実装"):
    return [{"id": f"w{i}", "kind": kind, "ref": str(i)} for i in range(n)]


# {
#   "責務": "台帳ツールの check サブコマンドを実行する",
#   "処理": ["指定の台帳で check を子プロセスとして動かす"],
#   "引数": {"ledger": "台帳ファイルのパス"},
#   "戻り値": {"result": "終了コードと出力を持つ CompletedProcess"}
# }
def run_check(ledger):
    return subprocess.run(
        [sys.executable, str(TOOL), "check", "--ledger", str(ledger)],
        capture_output=True,
        text=True,
    )


# {
#   "責務": "停止時フックを、指定のプロジェクトを向けて子プロセスとして実行する",
#   "処理": ["CLAUDE_PROJECT_DIR を project に向ける", "payload を標準入力に渡す"],
#   "引数": {"project": "テスト用プロジェクトのフォルダ", "payload": "標準入力に渡す辞書"},
#   "戻り値": {"result": "終了コードと出力を持つ CompletedProcess"}
# }
def run_hook(project, payload):
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(project)}
    return subprocess.run(
        [sys.executable, str(HOOK)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env=env,
    )


# {
#   "責務": "フックのテスト用プロジェクトを一時フォルダに作り、台帳ツールを複製する",
#   "処理": ["tmp_path の下に project を作る", "tools/batch_ledger.py を複製する"],
#   "引数": {"tmp_path": "pytest が用意した一時フォルダ"},
#   "戻り値": {"project": "テスト用プロジェクトのフォルダ"}
# }
def make_project(tmp_path):
    project = tmp_path / "project"
    (project / "tools").mkdir(parents=True)
    shutil.copy(TOOL, project / "tools" / "batch_ledger.py")
    return project


@pytest.mark.parametrize("n", [0, 7])
def test_check_fails_below_eight_when_candidates_remain(tmp_path, n):
    ledger = tmp_path / "ledger.json"
    write_ledger(ledger, make_items(n))
    result = run_check(ledger)
    assert result.returncode == 1
    assert "不足" in result.stderr


@pytest.mark.parametrize("n", [8, 10, 12])
def test_check_passes_eight_to_twelve(tmp_path, n):
    ledger = tmp_path / "ledger.json"
    write_ledger(ledger, make_items(n))
    result = run_check(ledger)
    assert result.returncode == 0
    assert result.stdout.strip() == "ok"


def test_check_fails_above_twelve(tmp_path):
    ledger = tmp_path / "ledger.json"
    write_ledger(ledger, make_items(13))
    assert run_check(ledger).returncode == 1


@pytest.mark.parametrize("n", [0, 3, 20])
def test_check_passes_any_count_when_no_candidates(tmp_path, n):
    ledger = tmp_path / "ledger.json"
    write_ledger(ledger, make_items(n), candidates=False)
    assert run_check(ledger).returncode == 0


def test_check_fails_on_invalid_kind(tmp_path):
    ledger = tmp_path / "ledger.json"
    items = make_items(8)
    items[0]["kind"] = "雑務"
    write_ledger(ledger, items)
    result = run_check(ledger)
    assert result.returncode == 1
    assert "kind" in result.stderr


def test_check_fails_on_duplicate_id(tmp_path):
    ledger = tmp_path / "ledger.json"
    items = make_items(8)
    items[1]["id"] = items[0]["id"]
    write_ledger(ledger, items)
    result = run_check(ledger)
    assert result.returncode == 1
    assert "重複" in result.stderr


def test_check_fails_on_broken_json(tmp_path):
    ledger = tmp_path / "ledger.json"
    ledger.write_text("{ broken", encoding="utf-8")
    result = run_check(ledger)
    assert result.returncode == 1
    assert "JSON" in result.stderr


def test_check_fails_when_ledger_missing(tmp_path):
    result = run_check(tmp_path / "none.json")
    assert result.returncode == 1
    assert "見つかりません" in result.stderr


def test_add_and_done_roundtrip(tmp_path):
    ledger = tmp_path / "ledger.json"
    write_ledger(ledger, [])
    add = subprocess.run(
        [
            sys.executable,
            str(TOOL),
            "add",
            "pr-1",
            "PR処理",
            "1",
            "--ledger",
            str(ledger),
        ],
        capture_output=True,
        text=True,
    )
    assert add.returncode == 0
    data = json.loads(ledger.read_text(encoding="utf-8"))
    assert data["in_progress"] == [{"id": "pr-1", "kind": "PR処理", "ref": "1"}]
    done = subprocess.run(
        [sys.executable, str(TOOL), "done", "pr-1", "--ledger", str(ledger)],
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0
    assert json.loads(ledger.read_text(encoding="utf-8"))["in_progress"] == []


def test_add_rejects_invalid_kind(tmp_path):
    ledger = tmp_path / "ledger.json"
    write_ledger(ledger, [])
    result = subprocess.run(
        [sys.executable, str(TOOL), "add", "x", "雑務", "1", "--ledger", str(ledger)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1


def test_hook_passes_when_stop_hook_active(tmp_path):
    project = make_project(tmp_path)
    write_ledger(project / ".claude" / "batch" / "ledger.json", make_items(0))
    assert run_hook(project, {"stop_hook_active": True}).returncode == 0


def test_hook_blocks_when_short(tmp_path):
    project = make_project(tmp_path)
    write_ledger(project / ".claude" / "batch" / "ledger.json", make_items(3))
    result = run_hook(project, {"stop_hook_active": False})
    assert result.returncode == 2
    assert "不足" in result.stderr


def test_hook_passes_when_ledger_missing(tmp_path):
    project = make_project(tmp_path)
    assert run_hook(project, {}).returncode == 0
