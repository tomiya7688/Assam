"""日本語の設計文書の見出し番号の連続性を検査する。

使い方: python tools/check_heading_numbers.py [リポジトリのルート]
対象は doc/jp/*.md と doc/jp/設計/*.md。
検査は次の点。
1. `## 3. 名前` のような番号付き見出しは、同じ階層の直前の番号の次であること(飛び番・重複の禁止)。
2. 番号の連続は、より浅い見出しが現れた時点で区切り直す(下位の階層は親の見出しごとに 1 から始まる)。
3. コードブロック(```か~~~で囲まれた部分)内の行は見出しとみなさない。
問題があれば終了コード1。
"""

import re
import sys
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parents[1]

# 区切り直し後の最初の番号として許す値(設計書の「## 0. 要約」にも対応する)。
START_NUMBERS = (0, 1)
# 見出し行。先頭の#の数(階層)と、「N. 」形式の番号を捕まえる。小数番号(1.1)は対象外。
NUMBERED_HEADING = re.compile(r"^(#{1,6}) (\d+)\. ")
# 任意の見出し行(番号の有無を問わず、階層の区切りに使う)。
ANY_HEADING = re.compile(r"^(#{1,6}) ")
# コードブロックの開始・終了を表す行頭の記号。
FENCE = re.compile(r"^\s*(```|~~~)")


# {"責務": "検査対象の文書ファイル一覧を集める", "処理": ["doc/jp直下の*.mdを集める", "doc/jp/設計直下の*.mdを集める", "ソートして返す"], "引数": ["root: リポジトリのルート"], "戻り値": ["検査対象のPathの一覧"], "副作用": ["ディレクトリを読む"], "エラー": ["対象ディレクトリが無ければ空の一覧を返す"]}
def target_files(root):
    jp = root / "doc" / "jp"
    if not jp.is_dir():
        return []
    files = sorted(jp.glob("*.md")) + sorted((jp / "設計").glob("*.md"))
    return [path for path in files if path.is_file()]


# {"責務": "1つの文書の番号付き見出しを検査し、問題の一覧を返す", "処理": ["行ごとに読み、コードブロック内を飛ばす", "見出しを見つけたら、より深い階層の番号をリセットする", "番号付き見出しは同じ階層の直前の番号+1かを確かめる", "問題を行番号つきで集める"], "引数": ["text: 文書の本文"], "戻り値": ["(行番号, メッセージ)の一覧(空なら問題なし)"], "副作用": ["なし"], "エラー": ["番号付き見出しが無ければ空の一覧を返す"]}
def check_text(text):
    problems = []
    # 階層(1〜6)ごとに、直前に現れた番号付き見出しの番号。区切りで消す。
    last = {}
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), start=1):
        # コードブロックの内側は見出しとして扱わない。
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        heading = ANY_HEADING.match(line)
        if not heading:
            continue
        level = len(heading.group(1))
        # この見出しより深い階層の番号は、親の見出しごとに数え直す。
        for deeper in [key for key in last if key > level]:
            del last[deeper]
        numbered = NUMBERED_HEADING.match(line)
        if not numbered:
            continue
        number = int(numbered.group(2))
        if level in last:
            expected = last[level] + 1
            if number != expected:
                problems.append(
                    (lineno, f"見出し番号が不連続です: {number} (期待は {expected})")
                )
        elif number not in START_NUMBERS:
            # 区切り直し後の最初の番号は 0(要約など)か 1 から始める。
            problems.append(
                (lineno, f"見出し番号の開始が不正です: {number} (0か1から始める)")
            )
        last[level] = number
    return problems


# {"責務": "全対象文書を検査し、問題を表示して終了コードを返す", "処理": ["対象の文書を順に読む", "文書ごとに見出し番号を検査する", "問題をFAIL行として標準出力へ並べる", "問題が無ければ検査した文書数を表示する"], "引数": ["argv: 引数の列(先頭はスクリプト名、省略可)"], "戻り値": ["終了コード(0: 問題なし、1: 問題あり)"], "副作用": ["ファイルを読む", "標準出力へ報告を書く"], "エラー": ["問題はすべて報告し、例外にしない"]}
def main(argv):
    root = Path(argv[1]) if len(argv) > 1 else DEFAULT_ROOT
    files = target_files(root)
    problems = []
    for path in files:
        text = path.read_text(encoding="utf-8")
        name = path.relative_to(root).as_posix()
        for lineno, message in check_text(text):
            problems.append(f"FAIL {name}:{lineno} {message}")
    for problem in problems:
        print(problem)
    if problems:
        return 1
    print(f"ok {len(files)} files")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
