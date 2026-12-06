"""Core v1 基底命令の文書を検査する（CIゲート）。

使い方: python tools/check_core_docs.py [--write]
命令セット仕様（日英）の「Core v1 基底命令表」の節は、マーカーの間に assam の基底表（Markdown）を持つ。
検査は、マーカーの間がコードから生成した表と一致するかを確かめる。--write を付けると生成し直す。
一致しなければ FAIL を出して終了コード1。
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from assam import core_tools  # noqa: E402

DOCS = ("doc/jp/命令セット仕様.md", "doc/en/instruction-set.md")


START = "<!-- core-basis:start -->"
END = "<!-- core-basis:end -->"


# {"責務": "文書の基底表の区間を取り出す", "処理": ["開始・終了マーカーの間の本文を返す"], "引数": ["text: 文書の本文"], "戻り値": ["(区間の前, 区間の本文, 区間の後)。マーカーが無ければNone"], "副作用": [], "エラー": []}
def split_block(text: str):
    if START not in text or END not in text:
        return None
    before, rest = text.split(START, 1)
    body, after = rest.split(END, 1)
    return before, body, after


# {"責務": "文書の基底表がコードの生成結果と一致するかを調べ、必要なら書き直す", "処理": ["マーカーの間を生成結果と比べる", "--writeなら生成結果で置き換える"], "引数": ["path: 文書のパス", "write: 書き直すならTrue"], "戻り値": ["問題の説明（問題が無ければNone）"], "副作用": ["writeのときはファイルを書く"], "エラー": ["マーカーが無い文書は問題として返す"]}
def check_doc(path: Path, write: bool):
    text = path.read_text(encoding="utf-8")
    parts = split_block(text)
    if parts is None:
        return f"{path.name}: core-basis markers are missing"
    before, body, after = parts
    expected = "\n" + core_tools.basis_markdown() + "\n"
    if body == expected:
        return None
    if write:
        path.write_text(before + START + expected + END + after, encoding="utf-8")
        return None
    return f"{path.name}: basis table is stale (run with --write)"


# {"責務": "全文書を検査（または書き直し）して結果を表示し、終了コードを返す", "処理": ["文書ごとに検査する", "1つでも問題があれば1を返す"], "引数": ["argv: 引数の列（先頭はスクリプト名、--writeで書き直す）"], "戻り値": ["終了コード"], "副作用": ["標準出力へ報告する", "--writeのときは文書を書く"], "エラー": []}
def main(argv) -> int:
    write = "--write" in argv[1:]
    problems = [p for p in (check_doc(ROOT / doc, write) for doc in DOCS) if p]
    for problem in problems:
        print(f"FAIL {problem}")
    if problems:
        return 1
    print(
        f"ok {len(DOCS)} documents match the {len(core_tools.basis())} basis instructions"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
