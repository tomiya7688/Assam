"""診断コードの説明一覧の検査(tools/check_diagnostic_list.py)の回帰テスト。"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import check_diagnostic_list as diag_check  # noqa: E402

# 説明一覧と使用箇所を1つのファイルにまとめた、テスト用のassam/core_tools.py。
TABLE_SOURCE = """\
DIAGNOSTIC_EXPLANATIONS = {
    "core.syntax.a": "説明A",
    "core.profile.b": "説明B",
}
LINT_EXPLANATIONS = {
    "lint.c": "説明C",
}
"""

# 使用箇所のファイル。文字列リテラルの先頭でコードを使う。
USE_SOURCE = """\
def run(flag):
    if flag:
        raise ValueError("core.syntax.a: 説明")
    return ["core.profile.b", "lint.c"]
"""


# {"責務": "テスト用の一時リポジトリに、assam/ の .py を書く", "処理": ["assam/ を作る", "与えた本文をファイルごとに書く"], "引数": ["root: 一時リポジトリのルート", "files: ファイル名と本文の辞書"], "戻り値": [],"副作用": ["ファイルを作る"], "エラー": []}
def make_repo(root, files):
    package = root / "assam"
    package.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (package / name).write_text(text, encoding="utf-8")
    return root


# {"責務": "検査を実行し、終了コードと標準出力を返す", "処理": ["main を引数つきで呼ぶ", "標準出力を取り出す"], "引数": ["root: 検査するリポジトリのルート", "capsys: pytestの標準出力の捕捉"], "戻り値": ["(終了コード, 標準出力の文字列)"], "副作用": ["標準出力を読み取る"], "エラー": []}
def run_check(root, capsys):
    code = diag_check.main(["check_diagnostic_list.py", str(root)])
    return code, capsys.readouterr().out


# {"責務": "説明一覧と使用箇所が一致すると、終了コード0と件数を返す", "処理": ["両方が揃った一時リポジトリを作る", "検査を実行する"], "引数": ["tmp_path: 一時ディレクトリ", "capsys: 標準出力の捕捉"], "戻り値": [],"副作用": ["ファイルを作る"], "エラー": []}
def test_match_is_ok(tmp_path, capsys):
    root = make_repo(tmp_path, {"core_tools.py": TABLE_SOURCE, "use.py": USE_SOURCE})
    code, out = run_check(root, capsys)
    assert code == 0
    assert out == "ok codes=3\n"


# {"責務": "使われているが説明の無いコードを FAIL にする", "処理": ["説明の無いコードを使う一時リポジトリを作る", "検査を実行する"], "引数": ["tmp_path: 一時ディレクトリ", "capsys: 標準出力の捕捉"], "戻り値": [],"副作用": ["ファイルを作る"], "エラー": []}
def test_missing_explanation_fails(tmp_path, capsys):
    use = USE_SOURCE + 'MORE = "core.syntax.new: 新しい"\n'
    root = make_repo(tmp_path, {"core_tools.py": TABLE_SOURCE, "use.py": use})
    code, out = run_check(root, capsys)
    assert code == 1
    assert "FAIL core.syntax.new" in out


# {"責務": "説明はあるが使われていないコードを FAIL にする", "処理": ["使用箇所を減らした一時リポジトリを作る", "検査を実行する"], "引数": ["tmp_path: 一時ディレクトリ", "capsys: 標準出力の捕捉"], "戻り値": [],"副作用": ["ファイルを作る"], "エラー": []}
def test_unused_explanation_fails(tmp_path, capsys):
    use = 'def run():\n    return ["core.syntax.a", "lint.c"]\n'
    root = make_repo(tmp_path, {"core_tools.py": TABLE_SOURCE, "use.py": use})
    code, out = run_check(root, capsys)
    assert code == 1
    assert out == "FAIL core.profile.b\n"


# {"責務": "説明が空のコードを FAIL にする", "処理": ["説明を空にした一時リポジトリを作る", "検査を実行する"], "引数": ["tmp_path: 一時ディレクトリ", "capsys: 標準出力の捕捉"], "戻り値": [],"副作用": ["ファイルを作る"], "エラー": []}
def test_empty_explanation_fails(tmp_path, capsys):
    table = TABLE_SOURCE.replace('"説明C"', '"  "')
    root = make_repo(tmp_path, {"core_tools.py": table, "use.py": USE_SOURCE})
    code, out = run_check(root, capsys)
    assert code == 1
    assert out == "FAIL lint.c\n"


# {"責務": "説明一覧の辞書の中の文字列は使用箇所に数えない", "処理": ["使用箇所の無い一覧だけのリポジトリを作る", "使われているコードが0件になることを確かめる"], "引数": ["tmp_path: 一時ディレクトリ"], "戻り値": [],"副作用": ["ファイルを作る"], "エラー": []}
def test_table_entries_are_not_usage(tmp_path):
    root = make_repo(tmp_path, {"core_tools.py": TABLE_SOURCE})
    listed, used = diag_check.collect(root)
    assert used == set()
    assert set(listed) == {"core.syntax.a", "core.profile.b", "lint.c"}


# {"責務": "実際のリポジトリの説明一覧が、使われている診断コードと一致する", "処理": ["リポジトリのルートで検査を実行する"], "引数": [], "戻り値": [], "副作用": ["ファイルを読む"], "エラー": []}
def test_repository_matches():
    assert diag_check.main(["check_diagnostic_list.py", str(ROOT)]) == 0
