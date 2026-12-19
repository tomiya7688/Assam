"""GitHub Actions のジョブ一覧(jobs API の JSON)から、ジョブごとの所要時間を表示する。

使い方: python tools/ci_timing_report.py <jobs.json> [--format text|json]
入力は {"jobs": [{"name", "started_at", "completed_at", "conclusion"}, ...]} の形式。
所要時間が求められないジョブ(時刻欠落)は秒数を None とし、一覧の末尾に置く。
ネットワークには接続しない。読み取りだけを行う。
"""

import argparse
import json
import sys
from datetime import datetime

# 時刻の末尾の "Z" を UTC 表記として扱うための置換先
UTC_SUFFIX = "+00:00"


# {"責務": "ISO 8601の時刻文字列を、末尾のZを含めてdatetimeに変換する", "処理": ["Noneや空文字ならNoneを返す", "末尾のZを+00:00に置き換える", "datetime.fromisoformatで解析する"], "引数": ["value: ISO 8601の時刻文字列、またはNone"], "戻り値": ["解析したdatetime、または時刻が無いときはNone"], "副作用": [], "エラー": ["形式が不正なら ValueError をそのまま送出する"]}
def _parse_timestamp(value):
    if not value:
        return None
    text = value[:-1] + UTC_SUFFIX if value.endswith("Z") else value
    return datetime.fromisoformat(text)


# {"責務": "開始と完了の時刻から所要秒数を求める", "処理": ["両方の時刻を解析する", "どちらかが欠けていればNoneを返す", "完了から開始を引いて秒に換算する"], "引数": ["started: 開始時刻のISO 8601文字列またはNone", "completed: 完了時刻のISO 8601文字列またはNone"], "戻り値": ["所要秒数(float)、時刻が欠けるときはNone"], "副作用": [], "エラー": ["時刻の形式が不正なら ValueError を送出する"]}
def parse_duration(started, completed):
    start = _parse_timestamp(started)
    end = _parse_timestamp(completed)
    if start is None or end is None:
        return None
    return (end - start).total_seconds()


# {"責務": "ジョブ一覧を、名前・所要秒数・結論の行に要約し、所要時間の降順に並べる", "処理": ["各ジョブの所要秒数を求める", "秒数がNoneのジョブは末尾に回す", "秒数の降順、同順は入力順で並べる"], "引数": ["jobs: jobsキーの要素のリスト(各要素はdict)"], "戻り値": ["{name, seconds, conclusion} のdictのリスト"], "副作用": [], "エラー": ["時刻の形式が不正なら ValueError を送出する"]}
def summarize(jobs):
    rows = []
    for job in jobs:
        rows.append(
            {
                "name": job.get("name"),
                "seconds": parse_duration(
                    job.get("started_at"), job.get("completed_at")
                ),
                "conclusion": job.get("conclusion"),
            }
        )
    # 秒数が無いものを後ろへ回し、残りは秒数の降順にする。sortは安定なので同順は入力順になる
    return sorted(
        rows,
        key=lambda row: (row["seconds"] is None, -(row["seconds"] or 0.0)),
    )


# {"責務": "要約の行を人が読むテキストに整形する", "処理": ["各行を 名前・秒数・結論 の1行にする", "秒数がNoneなら n/a と書く", "末尾に最長ジョブの秒数を合計として書く"], "引数": ["rows: summarizeの戻り値"], "戻り値": ["改行で区切った文字列"], "副作用": [], "エラー": []}
def format_text(rows):
    lines = []
    for row in rows:
        seconds = "n/a" if row["seconds"] is None else f"{row['seconds']:.1f}s"
        lines.append(f"{seconds:>10}  {row['name']}  [{row['conclusion']}]")
    longest = _longest_seconds(rows)
    if longest is None:
        lines.append("最長ジョブの合計: n/a")
    else:
        lines.append(f"最長ジョブの合計: {longest:.1f}s")
    return "\n".join(lines)


# {"責務": "要約の行から最長ジョブの秒数を求める", "処理": ["秒数があるすべての行の最大値を取る", "1つも無ければNoneを返す"], "引数": ["rows: summarizeの戻り値"], "戻り値": ["最大秒数(float)、無ければNone"], "副作用": [], "エラー": []}
def _longest_seconds(rows):
    values = [row["seconds"] for row in rows if row["seconds"] is not None]
    return max(values) if values else None


# {"責務": "要約の行をJSON文字列に変換する", "処理": ["jobsと最長秒数を1つのdictにまとめる", "日本語をそのまま残してJSONにする"], "引数": ["rows: summarizeの戻り値"], "戻り値": ["JSON文字列"], "副作用": [], "エラー": []}
def format_json(rows):
    document = {"jobs": rows, "longest_seconds": _longest_seconds(rows)}
    return json.dumps(document, ensure_ascii=False, indent=2)


# {"責務": "コマンドライン引数を解釈し、ジョブの所要時間を表示する", "処理": ["引数を解析する", "JSONファイルを読んでjobsを取り出す", "summarizeで要約し、指定形式で標準出力に書く"], "引数": ["argv: 引数のリスト(Noneならsys.argvを使う)"], "戻り値": ["終了コード(成功0、入力の不備は1)"], "副作用": ["入力ファイルを読む", "標準出力に書く", "不正な入力のとき標準エラーに書く"], "エラー": ["ファイルが無い・JSONや時刻が不正なら標準エラーに理由を出して1を返す"]}
def main(argv=None):
    parser = argparse.ArgumentParser(description="ジョブごとの所要時間を表示する")
    parser.add_argument("path", help="jobs APIのJSONファイル")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    args = parser.parse_args(argv)
    try:
        with open(args.path, encoding="utf-8") as handle:
            data = json.load(handle)
        rows = summarize(data["jobs"])
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
        print(f"入力を読めません: {error}", file=sys.stderr)
        return 1
    output = format_json(rows) if args.format == "json" else format_text(rows)
    print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
