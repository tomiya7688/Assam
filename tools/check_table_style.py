"""doc/ 配下の Markdown の表の記法の揺れを検査する。

使い方: python tools/check_table_style.py [リポジトリのルート]
対象は doc/ 配下のすべての *.md。
検査は次の3点。
1. 表の区切り行(| --- | :---: | ---: | の行)の列数が、直前のヘッダー行の列数と一致する。
2. 表の各行の列数が、ヘッダーの列数と一致する。
3. 表の直前に空行がある(表が段落に密着していない)。文書の先頭の表は対象外とする。
見出しセル・本文セルの前後の空白の揺れは検査しない(判断が割れるため)。
コードブロック(```か~~~で囲まれた部分)内の行は表とみなさない。
問題があれば終了コード1。
"""

import re
import sys
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parents[1]

# コードブロックの開始・終了を表す行頭の記号。
FENCE = re.compile(r"^\s*(```|~~~)")
# 区切り行の1つのセル(:---, ---:, :---: などコロン付きのハイフン列)。
DELIM_CELL = re.compile(r"^:?-+:?$")
# エスケープされた縦線(\|)は、セルの区切りとみなさないための一時的な記号に置き換える。
ESCAPED_PIPE = "\\|"
PLACEHOLDER = "\u0000"


# {"責務": "表の1行を、セルの列に分ける", "処理": ["前後の空白を除く", "エスケープされた縦線を一時記号に置き換える", "行頭と行末の縦線を外す", "縦線で分け、各セルの空白を除く"], "引数": ["line: 表の1行"], "戻り値": ["セルの文字列の一覧"], "副作用": ["なし"], "エラー": ["縦線が無い行は1つのセルとして返す"]}
def split_cells(line):
    body = line.strip().replace(ESCAPED_PIPE, PLACEHOLDER)
    if body.startswith("|"):
        body = body[1:]
    if body.endswith("|"):
        body = body[:-1]
    return [cell.strip() for cell in body.split("|")]


# {"責務": "行が区切り行の形かを判定する", "処理": ["縦線を含むかを確かめる", "各セルが :?-+:? の形かを確かめる"], "引数": ["line: 1行の文字列"], "戻り値": ["区切り行なら True"], "副作用": ["なし"], "エラー": ["なし"]}
def is_delimiter(line):
    if "|" not in line:
        return False
    return all(DELIM_CELL.match(cell) for cell in split_cells(line))


# {"責務": "表の行(ヘッダー・区切り以降の本文行)かを判定する", "処理": ["空行でないかを確かめる", "縦線を含むかを確かめる", "コードブロックの開始行でないかを確かめる"], "引数": ["line: 1行の文字列"], "戻り値": ["表の行なら True"], "副作用": ["なし"], "エラー": ["なし"]}
def is_row(line):
    return line.strip() != "" and "|" in line and not FENCE.match(line)


# {"責務": "指定行が表の先頭(ヘッダー行)かを判定する", "処理": ["縦線を含むかを確かめる", "次の行が区切り行かを確かめる"], "引数": ["lines: 文書の行の一覧", "index: 判定する行の位置(0始まり)"], "戻り値": ["表の先頭なら True"], "副作用": ["なし"], "エラー": ["次の行が無ければ False"]}
def is_header(lines, index):
    if "|" not in lines[index] or index + 1 >= len(lines):
        return False
    return is_delimiter(lines[index + 1])


# {"責務": "1つの文書の表を検査し、問題の一覧と表の数を返す", "処理": ["行ごとに読み、コードブロック内を飛ばす", "表の先頭を見つけたら、直前の空行・区切り行・本文行の列数を確かめる", "表の終わり(空行など)まで進める", "問題を行番号つきで集める"], "引数": ["text: 文書の本文"], "戻り値": ["(問題の一覧, 表の数)のタプル。問題は(行番号, メッセージ)の一覧"], "副作用": ["なし"], "エラー": ["表が無ければ空の一覧と0を返す"]}
def scan_text(text):
    problems = []
    tables = 0
    lines = text.splitlines()
    in_fence = False
    index = 0
    while index < len(lines):
        line = lines[index]
        # コードブロックの内側は表として扱わない。
        if FENCE.match(line):
            in_fence = not in_fence
            index += 1
            continue
        if in_fence or not is_header(lines, index):
            index += 1
            continue
        tables += 1
        header_cols = len(split_cells(line))
        # 表の直前は空行であること(文書の先頭の表は対象外)。
        if index > 0 and lines[index - 1].strip() != "":
            problems.append((index + 1, "表の直前に空行がありません"))
        delimiter_cols = len(split_cells(lines[index + 1]))
        if delimiter_cols != header_cols:
            problems.append(
                (
                    index + 2,
                    f"区切り行の列数が見出しと一致しません: {delimiter_cols} (期待は {header_cols})",
                )
            )
        # 区切り行の次から、表の終わりまで本文行の列数を確かめる。
        row = index + 2
        while row < len(lines) and is_row(lines[row]):
            cols = len(split_cells(lines[row]))
            if cols != header_cols:
                problems.append(
                    (
                        row + 1,
                        f"行の列数が見出しと一致しません: {cols} (期待は {header_cols})",
                    )
                )
            row += 1
        index = row
    return problems, tables


# {"責務": "検査対象の文書ファイル一覧を集める", "処理": ["doc/ 配下の *.md を再帰的に集める", "ファイルだけを残す", "ソートして返す"], "引数": ["root: リポジトリのルート"], "戻り値": ["検査対象のPathの一覧"], "副作用": ["ディレクトリを読む"], "エラー": ["doc/ が無ければ空の一覧を返す"]}
def target_files(root):
    doc = root / "doc"
    if not doc.is_dir():
        return []
    return sorted(path for path in doc.rglob("*.md") if path.is_file())


# {"責務": "全対象文書を検査し、問題を表示して終了コードを返す", "処理": ["対象の文書を順に読む", "文書ごとに表を検査する", "問題をFAIL行として標準出力へ並べる", "問題が無ければ文書数と表の数を表示する"], "引数": ["argv: 引数の列(先頭はスクリプト名、省略可。2番目はリポジトリのルート)"], "戻り値": ["終了コード(0: 問題なし、1: 問題あり)"], "副作用": ["ファイルを読む", "標準出力へ報告を書く"], "エラー": ["問題はすべて報告し、例外にしない"]}
def main(argv):
    root = Path(argv[1]) if len(argv) > 1 else DEFAULT_ROOT
    files = target_files(root)
    problems = []
    table_total = 0
    for path in files:
        text = path.read_text(encoding="utf-8")
        name = path.relative_to(root).as_posix()
        found, tables = scan_text(text)
        table_total += tables
        for lineno, message in found:
            problems.append(f"FAIL {name}:{lineno} {message}")
    for problem in problems:
        print(problem)
    if problems:
        return 1
    print(f"ok files={len(files)} tables={table_total}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
