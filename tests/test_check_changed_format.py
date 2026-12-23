"""変更ファイルの整形検査(tools/check_changed_format.py)の回帰テスト。"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "check_changed_format.py"
sys.path.insert(0, str(ROOT / "tools"))

import check_changed_format as checker  # noqa: E402


# {"責務": "一時リポジトリでgitコマンドを実行する", "処理": ["指定の引数でgitを実行する", "作者情報は固定の検査用の値を使う"], "引数": ["repo: リポジトリのパス", "args: gitの引数"], "戻り値": ["なし"], "副作用": ["gitを実行しリポジトリを変更する"], "エラー": ["gitが失敗したら CalledProcessError を送出する"]}
def git(repo, *args):
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=test",
            "-c",
            "user.email=test@example.invalid",
            *args,
        ],
        cwd=repo,
        check=True,
        capture_output=True,
    )


# {"責務": "一時リポジトリにファイルを書いてコミットする", "処理": ["親ディレクトリを作る", "UTF-8でファイルを書く", "全変更を追加してコミットする"], "引数": ["repo: リポジトリのパス", "relative: リポジトリからの相対パス", "text: ファイルの内容", "message: コミットメッセージ"], "戻り値": ["なし"], "副作用": ["ファイルを書きgitコミットを作る"], "エラー": ["gitが失敗したら CalledProcessError を送出する"]}
def commit_file(repo, relative, text, message):
    path = repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)


# {"責務": "基準コミットを持つ一時リポジトリを作る", "処理": ["gitリポジトリを初期化する", "整形済みの既存ファイルとkeep.txtをコミットする", "HEADのコミットIDを返す"], "引数": ["repo: 作るリポジトリのパス"], "戻り値": ["基準コミットのID文字列"], "副作用": ["リポジトリとコミットを作る"], "エラー": ["gitが失敗したら CalledProcessError を送出する"]}
def make_repo(repo):
    repo.mkdir(parents=True, exist_ok=True)
    git(repo, "init", "-q")
    commit_file(repo, "existing.py", "x = 1\n", "base")
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


# {"責務": "ツールをリポジトリ内で実行し、終了コードと出力を返す", "処理": ["リポジトリをカレントにしてツールを起動する", "標準出力と標準エラーを連結する"], "引数": ["repo: 実行するリポジトリのパス", "base: 基準のリビジョン"], "戻り値": ["(終了コード, 出力の文字列)のタプル"], "副作用": ["Pythonとgitとruffを実行する"], "エラー": ["ツールの起動に失敗したら OSError を送出する"]}
def run_tool(repo, base):
    result = subprocess.run(
        [sys.executable, str(TOOL), base],
        cwd=repo,
        capture_output=True,
        text=True,
    )
    return result.returncode, result.stdout + result.stderr


# {"責務": "整形済みの変更された .py は通過することを確かめる", "処理": ["整形済みの .py を基準の後に追加する", "ツールを実行する"], "引数": ["tmp_path: pytestの一時ディレクトリ"], "戻り値": ["なし"], "副作用": ["一時リポジトリを作る"], "エラー": ["終了コードが0でなければ検査が失敗する"]}
def test_formatted_change_passes(tmp_path):
    base = make_repo(tmp_path / "repo")
    commit_file(tmp_path / "repo", "good.py", "y = 2\n", "add good")
    code, output = run_tool(tmp_path / "repo", base)
    assert code == 0, output
    assert "ok files=1" in output


# {"責務": "整形されていない変更された .py を違反として検出することを確かめる", "処理": ["整形されていない .py を基準の後に追加する", "ツールを実行する", "違反のパスが出ることを確かめる"], "引数": ["tmp_path: pytestの一時ディレクトリ"], "戻り値": ["なし"], "副作用": ["一時リポジトリを作る"], "エラー": ["終了コードが1でなければ検査が失敗する"]}
def test_unformatted_change_fails(tmp_path):
    base = make_repo(tmp_path / "repo")
    commit_file(tmp_path / "repo", "bad.py", "y=2\n", "add bad")
    code, output = run_tool(tmp_path / "repo", base)
    assert code == 1, output
    assert "bad.py" in output
    assert "ok files" not in output


# {"責務": "基準より前の違反は対象にならないことを確かめる", "処理": ["基準に整形されていない既存ファイルを含める", "整形済みの .py だけを変更する", "ツールを実行する"], "引数": ["tmp_path: pytestの一時ディレクトリ"], "戻り値": ["なし"], "副作用": ["一時リポジトリを作る"], "エラー": ["既存の違反を拾えば終了コードが1になり検査が失敗する"]}
def test_only_changed_files_are_checked(tmp_path):
    repo = tmp_path / "repo"
    base = make_repo(repo)
    commit_file(repo, "old.py", "a=1\n", "unformatted but in base")
    base = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    commit_file(repo, "good.py", "b = 2\n", "add good")
    code, output = run_tool(repo, base)
    assert code == 0, output
    assert "ok files=1" in output


# {"責務": "Python以外の変更は対象外になることを確かめる", "処理": ["整形されていない .txt を基準の後に追加する", "ツールを実行する"], "引数": ["tmp_path: pytestの一時ディレクトリ"], "戻り値": ["なし"], "副作用": ["一時リポジトリを作る"], "エラー": ["対象外を拾えば終了コードが違い検査が失敗する"]}
def test_non_python_change_is_ignored(tmp_path):
    base = make_repo(tmp_path / "repo")
    commit_file(tmp_path / "repo", "notes.txt", "y=2\n", "add notes")
    code, output = run_tool(tmp_path / "repo", base)
    assert code == 0, output
    assert "ok files=0" in output


# {"責務": "変更が無い場合に対象0件で通過することを確かめる", "処理": ["基準をHEADにしてツールを実行する"], "引数": ["tmp_path: pytestの一時ディレクトリ"], "戻り値": ["なし"], "副作用": ["一時リポジトリを作る"], "エラー": ["終了コードが0でなければ検査が失敗する"]}
def test_no_changes_reports_zero_files(tmp_path):
    repo = tmp_path / "repo"
    make_repo(repo)
    code, output = run_tool(repo, "HEAD")
    assert code == 0, output
    assert "ok files=0" in output


# {"責務": "ruff が無い場合は skip して通過することを確かめる", "処理": ["整形されていない .py を変更する", "ruff の有無の判定を無しにする", "main を呼ぶ"], "引数": ["tmp_path: pytestの一時ディレクトリ", "monkeypatch: pytestの差し替え機能"], "戻り値": ["なし"], "副作用": ["一時リポジトリを作り、カレントディレクトリを変える"], "エラー": ["終了コードが0でなければ検査が失敗する"]}
def test_skips_when_ruff_missing(tmp_path, monkeypatch, capsys):
    repo = tmp_path / "repo"
    base = make_repo(repo)
    commit_file(repo, "bad.py", "y=2\n", "add bad")
    monkeypatch.chdir(repo)
    monkeypatch.setattr(checker, "ruff_available", lambda: False)
    assert checker.main(["check_changed_format.py", base]) == 0
    assert "skip ruff not installed" in capsys.readouterr().out


# {"責務": "違反行の接頭辞からパスだけを取り出すことを確かめる", "処理": ["ruffの出力の例を渡す", "取り出した一覧を比べる"], "引数": [], "戻り値": ["なし"], "副作用": ["なし"], "エラー": ["一覧が一致しなければ検査が失敗する"]}
def test_parse_violations_extracts_paths():
    output = (
        "Would reformat: a/b.py\nWould reformat: c.py\n1 file would be reformatted\n"
    )
    assert checker.parse_violations(output) == ["a/b.py", "c.py"]


# {"責務": "ruff が無い場合の判定関数が例外を出さずに真偽値を返すことを確かめる", "処理": ["判定関数を呼ぶ"], "引数": [], "戻り値": ["なし"], "副作用": ["なし"], "エラー": ["真偽値でなければ検査が失敗する"]}
def test_ruff_available_returns_bool():
    assert isinstance(checker.ruff_available(), bool)
