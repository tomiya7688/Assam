"""delegate_impl フックの判定を、子プロセスとして実行して確かめるテスト。

一時フォルダ・ホーム・プロジェクトはすべて tmp_path の下に置き、実リポジトリのカウントを汚さない。
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / ".claude" / "hooks" / "delegate_impl.py"
AGENTS_DIR = ROOT / ".claude" / "agents"


# {
#   "責務": {"make_env": "テスト用の環境変数を作り、実リポジトリに触れない場所を向ける"},
#   "処理": ["一時フォルダ・ホーム・プロジェクトを tmp_path の下に作る", "判定に効く環境変数を消す"],
#   "引数": {"tmp_path": "pytest が用意した一時フォルダ"},
#   "戻り値": {"env": "子プロセスに渡す環境変数の辞書", "project": "テスト用プロジェクトのフォルダ"}
# }
def make_env(tmp_path):
    tmp_dir = tmp_path / "tmp"
    home = tmp_path / "home"
    project = tmp_path / "project"
    for folder in (tmp_dir, home, project):
        folder.mkdir(parents=True, exist_ok=True)
    env = {
        key: value
        for key, value in os.environ.items()
        if key
        not in ("TEMP", "TMP", "TMPDIR", "USERPROFILE", "CLAUDE_ALLOW_DIRECT_IMPL")
    }
    env.update(
        {
            "TMPDIR": str(tmp_dir),
            "HOME": str(home),
            "CLAUDE_PROJECT_DIR": str(project),
        }
    )
    return env, project


# {
#   "責務": {"run_hook": "フックに入力を渡して実行し、拒否の理由を返す"},
#   "処理": ["入力を JSON にして標準入力へ渡す", "標準出力が空なら通したとみなす", "拒否なら理由の文字列を返す"],
#   "引数": {"payload": "フックへ渡すツール呼び出しの入力", "env": "子プロセスの環境変数"},
#   "戻り値": {"reason": "拒否の理由。通した場合は None"}
# }
def run_hook(payload, env):
    result = subprocess.run(
        [sys.executable, str(HOOK)],
        input=json.dumps(payload).encode("utf-8"),
        capture_output=True,
        env=env,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")
    text = result.stdout.decode("utf-8")
    if not text:
        return None
    output = json.loads(text)
    assert output["hookSpecificOutput"]["permissionDecision"] == "deny"
    return output["hookSpecificOutput"]["permissionDecisionReason"]


# {
#   "責務": {"bash_payload": "Bash ツールの入力を作る"},
#   "処理": ["コマンドを tool_input に入れる", "主担当として agent_id を付けない"],
#   "引数": {"command": "実行するコマンド", "cwd": "作業フォルダ", "agent_id": "サブエージェントの ID(主担当なら None)"},
#   "戻り値": {"payload": "フックへ渡す入力"}
# }
def bash_payload(command, cwd, agent_id=None):
    payload = {
        "session_id": "bash-test",
        "cwd": str(cwd),
        "tool_name": "Bash",
        "tool_input": {"command": command},
    }
    if agent_id:
        payload["agent_id"] = agent_id
    return payload


# {
#   "責務": {"agent_payload": "Agent ツールの入力を作る"},
#   "処理": ["subagent_type と model を tool_input に入れる"],
#   "引数": {"session_id": "セッション ID", "cwd": "作業フォルダ", "subagent_type": "サブエージェントの型", "model": "モデル名(None なら省略)"},
#   "戻り値": {"payload": "フックへ渡す入力"}
# }
def agent_payload(session_id, cwd, subagent_type, model=None):
    tool_input = {"subagent_type": subagent_type, "description": "d", "prompt": "p"}
    if model is not None:
        tool_input["model"] = model
    return {
        "session_id": session_id,
        "cwd": str(cwd),
        "tool_name": "Agent",
        "tool_input": tool_input,
    }


@pytest.mark.parametrize(
    "command",
    [
        "sed -i 's/a/b/' foo.py",
        "sed -i.bak 's/a/b/' src/foo.py",
        "echo x > foo.py",
        "cat x >> foo.ts",
        "tee foo.py < /dev/null",
        "python3 -c \"open('foo.py', 'w').write('x')\"",
        "python3 - <<'EOF'\nfrom pathlib import Path\nPath('foo.py').write_text('x')\nEOF",
    ],
)
def test_bash_write_to_source_is_denied(tmp_path, command):
    env, project = make_env(tmp_path)
    reason = run_hook(bash_payload(command, project), env)
    assert reason is not None
    assert reason.startswith("[delegate_impl] Bash でソースを書かないでください。")


@pytest.mark.parametrize(
    "command",
    [
        "cat foo.py",
        "rg -n 'def' foo.py",
        "sed -n 1,5p foo.py",
        "grep -n x foo.py | head -3",
        "echo x > notes.txt",
        "python3 -c \"print(open('foo.py').read())\"",
        "git diff > patch.diff",
        "python3 -m pytest -q",
    ],
)
def test_bash_reads_and_non_source_writes_pass(tmp_path, command):
    env, project = make_env(tmp_path)
    assert run_hook(bash_payload(command, project), env) is None


@pytest.mark.parametrize(
    "command",
    [
        "sed -i 's/a/b/' foo.py",
        "Set-Content -Path foo.py -Value 'x'",
        "cp a.txt foo.py",
    ],
)
def test_bash_write_by_subagent_is_denied(tmp_path, command):
    env, project = make_env(tmp_path)
    payload = bash_payload(command, project, agent_id="sub-1")
    reason = run_hook(payload, env)
    assert reason is not None
    assert reason.startswith("[delegate_impl] Bash でソースを書かないでください。")


@pytest.mark.parametrize(
    "command",
    [
        "Set-Content -Path foo.py -Value 'x'",
        "Out-File foo.ps1",
        "Add-Content -Path foo.py -Value 'x'",
        "Copy-Item a.txt foo.py",
        "Move-Item a.txt foo.py",
        "cp a.txt foo.py",
        "mv a.txt foo.py",
        "cp a.txt -Destination foo.py",
        "perl -pi -e 's/a/b/' foo.py",
        "perl -i.bak -ne 'print' foo.py",
        "cat x | tee foo.py",
        "[IO.File]::WriteAllText('foo.py', 'x')",
    ],
)
def test_extra_write_commands_are_denied(tmp_path, command):
    env, project = make_env(tmp_path)
    reason = run_hook(bash_payload(command, project), env)
    assert reason is not None
    assert reason.startswith("[delegate_impl] Bash でソースを書かないでください。")


@pytest.mark.parametrize(
    "command",
    [
        "Get-Content foo.py",
        "cp foo.py backup/",
        "Copy-Item foo.py backup/",
        "perl -ne 'print' foo.py",
        "perl -Mstrict -e 'print 1' foo.py",
        "cat foo.py",
        "rg -n 'def' foo.py",
    ],
)
def test_reads_and_non_source_destinations_pass(tmp_path, command):
    env, project = make_env(tmp_path)
    assert run_hook(bash_payload(command, project), env) is None
    assert run_hook(bash_payload(command, project, agent_id="sub-1"), env) is None


@pytest.mark.parametrize(
    "command",
    [
        # ヒアドキュメントの本文にある書込みの語は、書込みとみなさない
        "git commit -F - <<'EOF'\nSet-Content を含む説明\nEOF",
        # 引用符の中の書込みの語は、書込みとみなさない(宛先が .md なので通す)
        "printf '%s\\n' \"Set-Content を含む文\" > docs/x.md",
    ],
)
def test_words_inside_quotes_or_heredoc_body_pass(tmp_path, command):
    env, project = make_env(tmp_path)
    assert run_hook(bash_payload(command, project), env) is None


@pytest.mark.parametrize(
    "command",
    [
        "Set-Content -Path assam/x.py -Value 'x'",
        "sed -i 's/a/b/' assam/x.py",
        "echo hi > assam/x.py",
        # 引用符で囲んだ宛先も、本物の書込みなら拒否する
        "Set-Content -Path \"assam/x.py\" -Value 'x'",
        'echo hi > "assam/x.py"',
    ],
)
def test_real_writes_outside_quotes_are_denied(tmp_path, command):
    env, project = make_env(tmp_path)
    reason = run_hook(bash_payload(command, project), env)
    assert reason is not None
    assert reason.startswith("[delegate_impl] Bash でソースを書かないでください。")


def load_hook_module():
    # フックを関数として読み込み、保存の失敗を再現する(main は __main__ のときだけ動く)
    spec = importlib.util.spec_from_file_location("delegate_impl_under_test", HOOK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_quota_save_failure_is_denied(tmp_path, monkeypatch):
    hook = load_hook_module()
    monkeypatch.setattr(
        hook, "counts_path", lambda session_id: str(tmp_path / "c.json")
    )
    monkeypatch.setattr(hook, "save_counts", lambda path, counts: False)
    reason = hook.check_quota({"session_id": "x"}, "opus")
    assert reason == hook.QUOTA_SAVE_REASON


def test_unreadable_counts_deny_only_limited_calls(tmp_path):
    env, project = make_env(tmp_path)
    counts_dir = Path(env["TMPDIR"]) / "assam_delegate_counts"
    counts_dir.mkdir(parents=True)
    (counts_dir / "s-bad.json").write_text("not json", encoding="utf-8")
    reason = run_hook(
        agent_payload("s-bad", project, "implementer-sonnet", "sonnet"), env
    )
    assert reason is not None and "読み取れない" in reason
    # 上限の無い haiku と、読み取りの Bash は影響を受けない
    assert (
        run_hook(agent_payload("s-bad", project, "implementer", "haiku"), env) is None
    )
    assert run_hook(bash_payload("cat foo.py", project), env) is None


def test_counts_directory_blocked_by_file_denies_limited_calls(tmp_path):
    env, project = make_env(tmp_path)
    # 回数フォルダの場所にファイルがあると保存できないため、保守的に拒否する
    (Path(env["TMPDIR"]) / "assam_delegate_counts").write_text("x", encoding="utf-8")
    reason = run_hook(agent_payload("s-save", project, "implementer-opus", "opus"), env)
    assert reason is not None


def test_bash_write_to_scratch_passes(tmp_path):
    env, project = make_env(tmp_path)
    scratch = Path(env["TMPDIR"]) / "tmp_script.py"
    payload = bash_payload(f"cat > {scratch} <<'EOF'\nprint(1)\nEOF", project)
    assert run_hook(payload, env) is None


def test_sonnet_nineteenth_call_is_denied(tmp_path):
    env, project = make_env(tmp_path)
    for _ in range(18):
        payload = agent_payload("s-sonnet", project, "implementer-sonnet", "sonnet")
        assert run_hook(payload, env) is None
    reason = run_hook(
        agent_payload("s-sonnet", project, "implementer-sonnet", "sonnet"), env
    )
    assert reason is not None
    assert "sonnet" in reason and "18" in reason and "現在 18 回" in reason


def test_opus_third_call_is_denied(tmp_path):
    env, project = make_env(tmp_path)
    for _ in range(2):
        payload = agent_payload("s-opus", project, "implementer-opus", "opus")
        assert run_hook(payload, env) is None
    reason = run_hook(agent_payload("s-opus", project, "implementer-opus", "opus"), env)
    assert reason is not None
    assert "opus" in reason and "現在 2 回" in reason and "上限 2 回" in reason


def test_haiku_is_never_limited(tmp_path):
    env, project = make_env(tmp_path)
    for _ in range(25):
        payload = agent_payload("s-haiku", project, "implementer", "haiku")
        assert run_hook(payload, env) is None


def test_definition_model_counts_toward_limit(tmp_path):
    env, project = make_env(tmp_path)
    # 定義ファイルは実物をコピーして使う(実リポジトリには書かない)
    shutil.copytree(AGENTS_DIR, project / ".claude" / "agents")
    for _ in range(2):
        payload = agent_payload("s-def", project, "implementer-opus")
        assert run_hook(payload, env) is None
    reason = run_hook(agent_payload("s-def", project, "implementer-opus"), env)
    assert reason is not None and "opus" in reason


def test_counts_are_kept_per_session_and_in_temp_dir(tmp_path):
    env, project = make_env(tmp_path)
    for _ in range(2):
        run_hook(agent_payload("s-a", project, "implementer-opus", "opus"), env)
    # 別のセッションは影響を受けない
    assert (
        run_hook(agent_payload("s-b", project, "implementer-opus", "opus"), env) is None
    )
    counts_file = Path(env["TMPDIR"]) / "assam_delegate_counts" / "s-a.json"
    assert json.loads(counts_file.read_text(encoding="utf-8")) == {"opus": 2}
    assert (Path(env["TMPDIR"]) / "assam_delegate_counts" / "s-b.json").is_file()


def test_missing_model_is_still_denied(tmp_path):
    env, project = make_env(tmp_path)
    reason = run_hook(agent_payload("s-none", project, "general-purpose"), env)
    assert reason is not None and "モデルが指定されていません" in reason


def test_main_agent_source_edit_is_still_denied(tmp_path):
    env, project = make_env(tmp_path)
    payload = {
        "session_id": "edit-test",
        "cwd": str(project),
        "tool_name": "Edit",
        "tool_input": {"file_path": str(project / "foo.py")},
    }
    reason = run_hook(payload, env)
    assert reason is not None and "主担当はソースコードを直接編集できません" in reason
