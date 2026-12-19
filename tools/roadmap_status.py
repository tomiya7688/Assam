"""実装計画のWP表を読み、優先度ごとの件数とWP一覧を表示する。

使い方: python tools/roadmap_status.py [--format text|json] [--file 実装計画のパス]
既定の入力は doc/jp/設計/実装計画.md。表に状態列は無いため、状態は扱わず「優先」列だけを集計する。
読み取り専用で、入力ファイルは変更しない。
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PLAN = ROOT / "doc" / "jp" / "設計" / "実装計画.md"
HEADER_FIRST_CELL = "WP"


# {"責務": "実装計画Markdownから WP 表の行を辞書のリストとして取り出す", "処理": ["先頭セルが WP のヘッダ行を探す", "ヘッダ直後の区切り行を読み飛ばす", "表が途切れるまで '|' で始まる行を辞書にする", "セルはヘッダ名をキーにして前後の空白を除く"], "引数": ["text: 実装計画Markdownの全文"], "戻り値": ["行ごとの辞書のリスト（キーはヘッダ名）。表が無ければ空リスト"], "副作用": ["なし"], "エラー": ["列数がヘッダと違う行は読み飛ばす"]}
def parse_rows(text):
    rows = []
    headers = None
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            # 表が途切れたら、ヘッダ探索を続けずに止める
            if headers is not None:
                break
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if headers is None:
            if cells and cells[0] == HEADER_FIRST_CELL:
                headers = cells
            continue
        # 区切り行（---）は読み飛ばす
        if all(set(cell) <= set("-:") and cell for cell in cells):
            continue
        if len(cells) != len(headers):
            continue
        rows.append(dict(zip(headers, cells)))
    return rows


# {"責務": "WP行を優先列の値ごとに集計し、件数とWP idの一覧を作る", "処理": ["優先列の値を出現順に集める", "値ごとに件数を数える", "値ごとにWP idを並べる"], "引数": ["rows: parse_rowsの戻り値"], "戻り値": ["{\"total\": 総数, \"counts\": {優先: 件数}, \"ids\": {優先: [WP id]}}"], "副作用": ["なし"], "エラー": ["優先列が無い行は未指定として扱う"]}
def summarize(rows):
    counts = {}
    ids = {}
    for row in rows:
        priority = row.get("優先") or "未指定"
        counts[priority] = counts.get(priority, 0) + 1
        ids.setdefault(priority, []).append(row.get("WP", ""))
    return {"total": len(rows), "counts": counts, "ids": ids}


# {"責務": "集計結果を人が読むテキストに整形する", "処理": ["総数を先頭に書く", "優先ごとに件数とWP id一覧を1行ずつ書く"], "引数": ["summary: summarizeの戻り値"], "戻り値": ["複数行のテキスト"], "副作用": ["なし"], "エラー": ["なし"]}
def format_text(summary):
    lines = [f"WP総数: {summary['total']}"]
    for priority, count in summary["counts"].items():
        listed = ", ".join(summary["ids"][priority])
        lines.append(f"優先 {priority}: {count}件 [{listed}]")
    return "\n".join(lines)


# {"責務": "コマンドライン引数を読み、実装計画を集計して表示する", "処理": ["引数を解析する", "入力ファイルを読む", "表を解析して集計する", "指定形式で標準出力に書く"], "引数": ["argv: 引数のリスト（省略時はsys.argv[1:]）"], "戻り値": ["終了コード（成功は0）"], "副作用": ["入力ファイルを読む", "標準出力に書く"], "エラー": ["ファイルが無い場合は例外をそのまま出す"]}
def main(argv=None):
    parser = argparse.ArgumentParser(description="実装計画のWP優先度を集計する")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--file", type=Path, default=DEFAULT_PLAN)
    args = parser.parse_args(argv)
    text = args.file.read_text(encoding="utf-8")
    summary = summarize(parse_rows(text))
    if args.format == "json":
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(format_text(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
