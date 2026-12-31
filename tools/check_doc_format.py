"""変更された Markdown/YAML ファイルを prettier --check で検査する。

使い方: python tools/check_doc_format.py [基準のgitリビジョン [対象のgitリビジョン]]
既定は origin/main と HEAD。追加・変更・名前変更されたファイルだけが対象。
事前に npm ci --prefix tools/format で固定版の prettier を入れておく。
"""

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRETTIER = (
    ROOT / "tools" / "format" / "node_modules" / "prettier" / "bin" / "prettier.cjs"
)
PATTERNS = ("*.md", "*.yml", "*.yaml")


# {"責務": "基準から対象までに変更されたMarkdown/YAMLの一覧を集める", "処理": ["git diff -z --name-only --diff-filter=ACMR base...head を実行する", "NUL区切りの出力を分ける"], "引数": ["base: 基準のgitリビジョン", "head: 対象のgitリビジョン", "root: リポジトリのルート"], "戻り値": ["ルートからの相対パスの一覧"], "副作用": ["gitを実行する"], "エラー": ["gitが失敗したら CalledProcessError"]}
def changed_doc_files(base, head, root):
    output = subprocess.run(
        [
            "git",
            "diff",
            "-z",
            "--name-only",
            "--diff-filter=ACMR",
            f"{base}...{head}",
            "--",
            *PATTERNS,
        ],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    ).stdout
    return [name for name in output.split("\0") if name]


# {"責務": "変更されたMarkdown/YAMLの整形を検査して終了コードを返す", "処理": ["対象を集める", "対象が無ければ成功とする", "nodeかprettierが無ければ失敗とする", "prettier --check を実行する"], "引数": ["argv: [base [head]]", "root: リポジトリのルート", "prettier: prettierの入口スクリプトのパス"], "戻り値": ["0は合格、1は違反か準備不足"], "副作用": ["gitとprettierを実行し、結果を出力する"], "エラー": ["gitが失敗したら CalledProcessError"]}
def main(argv=None, root=ROOT, prettier=PRETTIER):
    argv = sys.argv[1:] if argv is None else argv
    base = argv[0] if argv else "origin/main"
    head = argv[1] if len(argv) > 1 else "HEAD"
    files = changed_doc_files(base, head, root)
    if not files:
        print("ok files=0")
        return 0
    node = shutil.which("node")
    if node is None or not Path(prettier).is_file():
        print("FAIL prettier not installed; run: npm ci --prefix tools/format")
        return 1
    sys.stdout.flush()
    result = subprocess.run(
        [node, str(prettier), "--check", "--", *files], cwd=root
    ).returncode
    if result:
        print(f"FAIL files={len(files)}")
        return 1
    print(f"ok files={len(files)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
