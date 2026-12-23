"""変更された Python ファイルを ruff format --check で検査する。

使い方: python tools/check_changed_format.py [基準のgitリビジョン]
既定の基準は origin/main。CI の整形手順と同じく、基準から HEAD までに
追加・変更・名前変更された *.py だけを対象にする(--diff-filter=ACMR)。
検査は次の4点。
1. 変更された .py が無ければ "ok files=0" と出して終了コード0。
2. ruff が入っていなければ "skip ruff not installed" と出して終了コード0。
3. 違反があれば対象を列挙して終了コード1。
4. 違反が無ければ "ok files=N" と出して終了コード0。
"""

import importlib.util
import subprocess
import sys

DEFAULT_BASE = "origin/main"
# ruff format --check が違反ファイルを示す行の接頭辞。
WOULD_REFORMAT = "Would reformat: "


# {"責務": "gitのリポジトリのルートを求める", "処理": ["git rev-parse --show-toplevel を実行する", "前後の空白を除く"], "引数": ["cwd: 実行場所のパス"], "戻り値": ["リポジトリのルートのパス文字列"], "副作用": ["gitを実行する"], "エラー": ["gitのリポジトリ外なら CalledProcessError を送出する"]}
def repo_root(cwd):
    output = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return output.strip()


# {"責務": "基準から HEAD までに変更された Python ファイルの一覧を集める", "処理": ["git diff -z --name-only --diff-filter=ACMR base...HEAD -- *.py を実行する", "NUL区切りの出力を分ける", "空の要素を除く"], "引数": ["base: 基準のgitリビジョン", "root: gitのリポジトリのルート"], "戻り値": ["変更された .py のパスの一覧(ルートからの相対パス)"], "副作用": ["gitを実行する"], "エラー": ["基準が存在しない場合などgitが失敗したら CalledProcessError を送出する"]}
def changed_python_files(base, root):
    output = subprocess.run(
        [
            "git",
            "diff",
            "-z",
            "--name-only",
            "--diff-filter=ACMR",
            f"{base}...HEAD",
            "--",
            "*.py",
        ],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return [name for name in output.split("\0") if name]


# {"責務": "ruff を Python から使えるかを確かめる", "処理": ["ruff モジュールの場所を探す"], "引数": [], "戻り値": ["ruff が入っていれば True"], "副作用": ["なし"], "エラー": ["なし"]}
def ruff_available():
    return importlib.util.find_spec("ruff") is not None


# {"責務": "対象ファイルを ruff format --check で検査し、結果を返す", "処理": ["python -m ruff format --check -- files を リポジトリのルートで実行する", "終了コードと出力を返す"], "引数": ["files: 検査する .py のパスの一覧", "root: 実行場所のリポジトリのルート"], "戻り値": ["subprocess.CompletedProcess(終了コード・標準出力・標準エラー)"], "副作用": ["ruff を実行する"], "エラー": ["ruff の起動に失敗したら OSError を送出する"]}
def run_ruff_check(files, root):
    return subprocess.run(
        [sys.executable, "-m", "ruff", "format", "--check", "--", *files],
        cwd=root,
        capture_output=True,
        text=True,
    )


# {"責務": "ruff の出力から違反ファイルの一覧を取り出す", "処理": ["出力の各行を見る", "Would reformat: の接頭辞を持つ行からパスを取り出す"], "引数": ["output: ruff の標準出力と標準エラーを連結した文字列"], "戻り値": ["違反ファイルのパスの一覧(出現順)"], "副作用": ["なし"], "エラー": ["違反行が無ければ空の一覧を返す"]}
def parse_violations(output):
    return [
        line[len(WOULD_REFORMAT) :].strip()
        for line in output.splitlines()
        if line.startswith(WOULD_REFORMAT)
    ]


# {"責務": "変更された Python ファイルの整形を検査し、結果を報告する", "処理": ["基準を決める(引数が無ければ origin/main)", "リポジトリのルートと変更ファイルを求める", "対象が無ければ ok files=0 で終了する", "ruff が無ければ skip で終了する", "ruff format --check を実行し、違反を列挙する"], "引数": ["argv: コマンドライン引数(argv[1] が基準のリビジョン)"], "戻り値": ["終了コード(0: 整形済み・対象なし・skip、1: 違反または ruff の異常終了)"], "副作用": ["gitとruffを実行する", "標準出力に結果を書く"], "エラー": ["基準が存在しない場合などgitが失敗したら例外を送出する"]}
def main(argv):
    base = argv[1] if len(argv) > 1 else DEFAULT_BASE
    root = repo_root(".")
    files = changed_python_files(base, root)
    if not files:
        print("ok files=0")
        return 0
    if not ruff_available():
        print("skip ruff not installed")
        return 0
    result = run_ruff_check(files, root)
    if result.returncode == 0:
        print(f"ok files={len(files)}")
        return 0
    if result.returncode != 1:
        print(result.stderr, end="", file=sys.stderr)
        print(f"error ruff exited with {result.returncode}")
        return 1
    violations = parse_violations(result.stdout + result.stderr)
    for path in violations:
        print(f"{WOULD_REFORMAT}{path}")
    print(f"violations={len(violations)} files={len(files)}")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
