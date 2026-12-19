"""doc/配下のMarkdownファイルについて、行数とバイト数を一覧にする。

使い方: python tools/doc_size_report.py [--format text|json] [--top N] [--min-lines N] [--root DIR]
既定は行数の降順で、テキスト表示する。パスはルートからの相対パス(posix形式)で表す。
"""

import argparse
import json
import sys
from pathlib import Path

DOC_DIR_NAME = "doc"
MARKDOWN_SUFFIX = ".md"


# {"責務": "バイト列の行数を数える(wc -l相当。末尾が改行で終わらない最終行も1行として数える)", "処理": ["改行の個数を数える", "末尾が改行でなければ1を足す"], "引数": ["data: ファイルのバイト列"], "戻り値": ["行数(空なら0)"], "副作用": [], "エラー": []}
def count_lines(data):
    newlines = data.count(b"\n")
    if data and not data.endswith(b"\n"):
        newlines += 1
    return newlines


# {"責務": "root/doc配下のMarkdownファイルの行数とバイト数を集めて、行数の降順に並べる", "処理": ["doc/が無ければ空リストを返す", "doc/以下を再帰的に走査する", "拡張子.mdのファイルだけを対象にする", "バイト列から行数を数える", "行数の降順、同数はパスの昇順に並べる"], "引数": ["root: リポジトリのルートディレクトリ(Path)"], "戻り値": ["[{'path': 相対posixパス, 'lines': 行数, 'bytes': バイト数}] の一覧"], "副作用": ["ファイルを読む"], "エラー": ["読み取れないファイルがあれば OSError をそのまま送出する"]}
def collect(root):
    root = Path(root)
    doc_dir = root / DOC_DIR_NAME
    if not doc_dir.is_dir():
        return []
    rows = []
    for path in doc_dir.rglob("*"):
        if not path.is_file() or path.suffix != MARKDOWN_SUFFIX:
            continue
        data = path.read_bytes()
        rows.append(
            {
                "path": path.relative_to(root).as_posix(),
                "lines": count_lines(data),
                "bytes": len(data),
            }
        )
    rows.sort(key=lambda row: (-row["lines"], row["path"]))
    return rows


# {"責務": "行数の下限で絞り込み、先頭N件に制限する", "処理": ["min_linesが指定されていれば行数がその値以上の行だけ残す", "topが指定されていれば先頭top件に切る"], "引数": ["rows: collectの戻り値", "top: 表示件数の上限(None なら無制限)", "min_lines: 行数の下限(None なら無制限)"], "戻り値": ["絞り込み後の一覧(元の順序を保つ)"], "副作用": [], "エラー": []}
def select(rows, top=None, min_lines=None):
    result = list(rows)
    if min_lines is not None:
        result = [row for row in result if row["lines"] >= min_lines]
    if top is not None:
        result = result[:top]
    return result


# {"責務": "一覧を人が読むテキスト表にする", "処理": ["見出し行を付ける", "行数・バイト数・パスを右寄せ/左寄せで並べる", "行ごとに改行で連結する"], "引数": ["rows: 表示する一覧"], "戻り値": ["テキスト表(末尾改行あり。一覧が空なら見出しだけ)"], "副作用": [], "エラー": []}
def format_text(rows):
    lines = [f"{'lines':>8}  {'bytes':>10}  path"]
    for row in rows:
        lines.append(f"{row['lines']:>8}  {row['bytes']:>10}  {row['path']}")
    return "\n".join(lines) + "\n"


# {"責務": "一覧をJSON文字列にする", "処理": ["一覧をJSON配列として整形する", "日本語をそのまま出す"], "引数": ["rows: 表示する一覧"], "戻り値": ["JSON文字列(インデント2、末尾改行あり)"], "副作用": [], "エラー": []}
def format_json(rows):
    return json.dumps(rows, ensure_ascii=False, indent=2) + "\n"


# {"責務": "コマンドライン引数を読み取る", "処理": ["形式・件数・下限・ルートを定義する", "引数を解析する"], "引数": ["argv: コマンドライン引数(先頭にプログラム名を含む)"], "戻り値": ["解析済みの名前空間"], "副作用": [], "エラー": ["不正な引数は argparse が終了させる"]}
def parse_args(argv):
    parser = argparse.ArgumentParser(
        description="doc/配下のMarkdownの行数とバイト数を一覧する"
    )
    parser.add_argument(
        "--format", choices=["text", "json"], default="text", help="出力形式"
    )
    parser.add_argument("--top", type=int, default=None, help="表示件数の上限")
    parser.add_argument("--min-lines", type=int, default=None, help="行数の下限")
    parser.add_argument(
        "--root", default=None, help="リポジトリのルート(既定はこのファイルの親の親)"
    )
    return parser.parse_args(argv[1:])


# {"責務": "文書サイズ一覧を集計し、指定形式で標準出力に表示する", "処理": ["引数を読む", "ルートを決めて集める", "絞り込みをかける", "形式に応じて表示する"], "引数": ["argv: コマンドライン引数(先頭にプログラム名を含む)"], "戻り値": ["終了コード(常に0)"], "副作用": ["ファイルを読む", "標準出力へ一覧を書く"], "エラー": ["不正な引数は argparse が終了させる"]}
def main(argv):
    args = parse_args(argv)
    root = Path(args.root) if args.root else Path(__file__).resolve().parents[1]
    rows = select(collect(root), top=args.top, min_lines=args.min_lines)
    if args.format == "json":
        sys.stdout.write(format_json(rows))
    else:
        sys.stdout.write(format_text(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
