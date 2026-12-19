"""コミット履歴を作業単位（PR番号ごと）にまとめ、追加・削除行数と目安(5000行)到達を表示する。

使い方:
  python tools/work_unit_history.py [--base 基準] [--head 先端] [--log-file 文字列ファイル]
                                    [--format text|json] [--target 目安行数]
--log-file を指定すると git を実行せず、そのファイルの
「git log --numstat --format=%H%x09%s」形式の出力を読む（テスト用）。
件名の「(#NN)」を PR 番号とみなし、無いコミットは「no-pr」にまとめる。
"""

import argparse
import json
import re
import subprocess
import sys

TARGET_LINES = 5000
NO_PR = "no-pr"

PR_PATTERN = re.compile(r"\(#(\d+)\)")
HASH_PATTERN = re.compile(r"^[0-9a-f]{7,64}$")
COUNT_PATTERN = re.compile(r"^(\d+|-)$")


# {"責務": "numstat の1行を追加・削除行数へ変換する", "処理": ["タブ区切り3項目か確かめる", "バイナリ '-' は 0 とする", "数値に変換する"], "引数": ["line: numstat の1行"], "戻り値": ["(追加, 削除) の組、numstat 行でなければ None"], "副作用": [], "エラー": []}
def _parse_numstat_line(line):
    parts = line.split("\t")
    if len(parts) != 3:
        return None
    if not (COUNT_PATTERN.match(parts[0]) and COUNT_PATTERN.match(parts[1])):
        return None
    added = 0 if parts[0] == "-" else int(parts[0])
    deleted = 0 if parts[1] == "-" else int(parts[1])
    return added, deleted


# {"責務": "件名から PR 番号を取り出す", "処理": ["最初の (#NN) を探す", "見つかれば整数を返す"], "引数": ["subject: コミットの件名"], "戻り値": ["PR 番号（無ければ None）"], "副作用": [], "エラー": []}
def _pr_number(subject):
    match = PR_PATTERN.search(subject)
    return int(match.group(1)) if match else None


# {"責務": "git log --numstat の出力を作業単位の一覧へ変換する", "処理": ["コミット見出し行とnumstat行を区別する", "PR番号ごとに追加・削除行数を合計する", "PR番号の昇順に並べ、no-pr は最後に置く"], "引数": ["text: git log --numstat --format=%H%x09%s の出力"], "戻り値": ["単位の dict のリスト {pr, subject, added, deleted, total}"], "副作用": [], "エラー": []}
def parse_numstat(text):
    units = {}
    current_key = None
    for line in text.splitlines():
        counts = _parse_numstat_line(line)
        if counts is not None:
            if current_key is None:
                continue
            unit = units[current_key]
            unit["added"] += counts[0]
            unit["deleted"] += counts[1]
            continue
        header = line.split("\t", 1)
        if len(header) != 2 or not HASH_PATTERN.match(header[0]):
            # 空行や想定外の行は無視する
            continue
        subject = header[1]
        pr = _pr_number(subject)
        key = pr if pr is not None else NO_PR
        current_key = key
        if key not in units:
            units[key] = {
                "pr": key,
                "subject": subject,
                "added": 0,
                "deleted": 0,
                "total": 0,
            }
    for unit in units.values():
        unit["total"] = unit["added"] + unit["deleted"]
    # PR 番号の昇順に並べ、PR の無いコミットの単位は最後に置く
    numbered = sorted(
        (unit for key, unit in units.items() if key != NO_PR),
        key=lambda unit: unit["pr"],
    )
    if NO_PR in units:
        numbered.append(units[NO_PR])
    return numbered


# {"責務": "各単位に目安への到達結果と注記を付ける", "処理": ["合計が目安以上なら到達とする", "未到達なら不足行数を注記に書く"], "引数": ["units: parse_numstat の戻り値", "target: 目安行数"], "戻り値": ["注記 reached と note を追加した dict のリスト"], "副作用": [], "エラー": []}
def annotate(units, target=TARGET_LINES):
    annotated = []
    for unit in units:
        reached = unit["total"] >= target
        if reached:
            note = f"目安 {target} 行に到達"
        else:
            note = f"目安 {target} 行に {target - unit['total']} 行不足"
        annotated.append({**unit, "reached": reached, "note": note})
    return annotated


# {"責務": "単位一覧を人が読むテキストに整形する", "処理": ["単位ごとに PR・合計・内訳・注記・件名を1行にする"], "引数": ["units: parse_numstat の戻り値", "target: 目安行数"], "戻り値": ["整形済みの文字列"], "副作用": [], "エラー": []}
def format_text(units, target=TARGET_LINES):
    lines = []
    for unit in annotate(units, target):
        label = f"#{unit['pr']}" if unit["pr"] != NO_PR else NO_PR
        lines.append(
            f"{label}: 合計 {unit['total']} 行"
            f"（追加 {unit['added']}、削除 {unit['deleted']}）"
            f" / {unit['note']} / {unit['subject']}"
        )
    return "\n".join(lines)


# {"責務": "基準から先端までのコミット履歴を git log から取得する", "処理": ["git log --numstat --format=%H%x09%s base..head を実行する", "標準出力を返す"], "引数": ["base: 基準のリビジョン", "head: 先端のリビジョン"], "戻り値": ["git log の出力文字列"], "副作用": ["git を実行する"], "エラー": ["git が失敗したら CalledProcessError を出す"]}
def read_git_log(base, head):
    return subprocess.run(
        ["git", "log", "--numstat", "--format=%H%x09%s", f"{base}..{head}"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout


# {"責務": "コマンドライン引数を解釈し、作業単位の履歴を表示する", "処理": ["引数を読む", "ログファイルか git log から本文を得る", "単位へ集計して text か json で表示する"], "引数": ["argv: コマンドライン引数"], "戻り値": ["終了コード(常に0)"], "副作用": ["標準出力へ報告を書く", "--log-file 無しなら git を実行する"], "エラー": ["git が失敗したら例外をそのまま出す"]}
def main(argv):
    parser = argparse.ArgumentParser(description="コミット履歴を作業単位ごとに集計する")
    parser.add_argument("--base", default="origin/main", help="基準のリビジョン")
    parser.add_argument("--head", default="HEAD", help="先端のリビジョン")
    parser.add_argument(
        "--log-file", help="git log の出力を保存したファイル（テスト用）"
    )
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--target", type=int, default=TARGET_LINES, help="目安行数")
    args = parser.parse_args(argv[1:])

    if args.log_file:
        with open(args.log_file, encoding="utf-8") as handle:
            text = handle.read()
    else:
        text = read_git_log(args.base, args.head)

    units = parse_numstat(text)
    if args.format == "json":
        print(json.dumps(annotate(units, args.target), ensure_ascii=False, indent=2))
    else:
        print(format_text(units, args.target))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
