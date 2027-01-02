"""tools/check_doc_format.py の検査。"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import check_doc_format as doc_format  # noqa: E402


# {"責務": "テスト用のgit操作をする", "処理": ["利用者設定と署名を固定してgitを実行する"], "引数": ["root: リポジトリ", "args: gitの引数"], "戻り値": [], "副作用": ["gitを実行する"], "エラー": ["失敗は CalledProcessError"]}
def git(root, *args):
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        + ["-c", "commit.gpgsign=false", *args],
        cwd=root,
        check=True,
        capture_output=True,
    )


# {"責務": "基準コミットの後に指定ファイルを足したリポジトリを作る", "処理": ["空の基準コミットを作る", "ファイルを書いてコミットする"], "引数": ["root: 作成先", "names: 追加するファイル名"], "戻り値": [], "副作用": ["ファイルとコミットを作る"], "エラー": ["gitの失敗は CalledProcessError"]}
def make_repo(root, *names):
    git(root, "init", "-q")
    git(root, "commit", "-q", "--allow-empty", "-m", "base")
    git(root, "tag", "base")
    for name in names:
        (root / name).write_text("x\n", encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", "head")


# {"責務": "MarkdownとYAMLだけが対象になることを確かめる", "処理": ["複数種類のファイルを足す", "一覧を比べる"], "引数": ["tmp_path: 一時ディレクトリ"], "戻り値": [], "副作用": ["一時リポジトリを作る"], "エラー": ["不一致はAssertionError"]}
def test_only_markdown_and_yaml_are_collected(tmp_path):
    make_repo(tmp_path, "a.md", "b.yml", "c.yaml", "d.py", "日本語.md")
    files = doc_format.changed_doc_files("base", "HEAD", tmp_path)
    assert sorted(files) == ["a.md", "b.yml", "c.yaml", "日本語.md"]


# {"責務": "対象が無ければprettier無しでも成功することを確かめる", "処理": ["対象外だけを足して実行する"], "引数": ["tmp_path: 一時ディレクトリ"], "戻り値": [], "副作用": ["一時リポジトリを作る"], "エラー": ["不一致はAssertionError"]}
def test_no_targets_passes(tmp_path):
    make_repo(tmp_path, "d.py")
    assert doc_format.main(["base"], tmp_path, tmp_path / "missing") == 0


# {"責務": "prettierが無いのに対象があれば失敗することを確かめる", "処理": ["存在しないパスを指定して実行する"], "引数": ["tmp_path: 一時ディレクトリ"], "戻り値": [], "副作用": ["一時リポジトリを作る"], "エラー": ["不一致はAssertionError"]}
def test_missing_prettier_fails(tmp_path):
    make_repo(tmp_path, "a.md")
    assert doc_format.main(["base"], tmp_path, tmp_path / "missing") == 1


# {"責務": "prettierの終了コードが合否に反映されることを確かめる", "処理": ["終了コードを返すだけの代役scriptを使って実行する"], "引数": ["tmp_path: 一時ディレクトリ", "code: 代役の終了コード", "expected: 期待する終了コード"], "戻り値": [], "副作用": ["一時リポジトリを作る"], "エラー": ["不一致はAssertionError"]}
@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
@pytest.mark.parametrize("code,expected", [(0, 0), (1, 1), (2, 1)])
def test_prettier_exit_code_decides(tmp_path, code, expected):
    make_repo(tmp_path, "a.md")
    fake = tmp_path / "fake.cjs"
    fake.write_text(f"process.exit({code});\n", encoding="utf-8")
    assert doc_format.main(["base"], tmp_path, fake) == expected


# {"責務": "基準にある未整形の文書は変更が無ければ検査せず、変更されて未整形なら違反にすることを確かめる", "処理": ["未整形の文書を基準コミットに置く", "変更なしで実行して0を確かめる", "同じ文書を未整形のまま変更して実行し1を確かめる"], "引数": ["tmp_path: 一時ディレクトリ"], "戻り値": [], "副作用": ["一時リポジトリを作り、実際のprettierを実行する"], "エラー": ["不一致はAssertionError"]}
@pytest.mark.skipif(
    shutil.which("node") is None or not doc_format.PRETTIER.is_file(),
    reason="node or prettier is not installed",
)
def test_only_changed_documents_are_checked(tmp_path):
    git(tmp_path, "init", "-q")
    (tmp_path / "old.md").write_text("#  Old\n\n*   a\n", encoding="utf-8")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "tag", "base")
    git(tmp_path, "commit", "-q", "--allow-empty", "-m", "head")
    assert doc_format.main(["base"], tmp_path) == 0
    (tmp_path / "old.md").write_text("#  Old2\n\n*   b\n", encoding="utf-8")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "change")
    assert doc_format.main(["base"], tmp_path) == 1
