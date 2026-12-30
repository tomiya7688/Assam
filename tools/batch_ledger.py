"""並列バッチの台帳 (.claude/batch/ledger.json) を読み書きし、件数の規則を検査する。

サブコマンド:
  check [--ledger PATH]          台帳を検査する。満たせば ok と出して 0、満たさなければ理由を出して 1。
  add ID KIND REF [--ledger P]   in_progress に作業を追加する。
  done ID [--ledger PATH]        in_progress から作業を削除する。
標準入力は使わない。
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LEDGER = ROOT / ".claude" / "batch" / "ledger.json"
KINDS = ("PR処理", "PR作成", "設計", "実装", "評価・設計書・Issue", "Issue確認", "学習")
MIN_BATCH = 8
MAX_BATCH = 12


# {
#   "責務": "台帳ファイルを読み、辞書として返す",
#   "処理": ["ファイルが無ければエラー", "JSON が壊れていればエラー", "形式(in_progress が配列、candidates_remaining が真偽値)を確かめる"],
#   "引数": {"path": "台帳ファイルのパス"},
#   "戻り値": {"data": "台帳の辞書"},
#   "エラー": "ファイル無し・JSON 不正・形式不正は ValueError を投げる",
#   "補足": "実リポジトリの台帳を読むだけで書き換えない"
# }
def load_ledger(path):
    path = Path(path)
    if not path.is_file():
        raise ValueError(f"台帳が見つかりません: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"台帳の JSON が壊れています: {exc}") from exc
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("in_progress"), list)
        or not isinstance(data.get("candidates_remaining"), bool)
    ):
        raise ValueError(
            "台帳の形式が違います（in_progress は配列、candidates_remaining は真偽値）"
        )
    return data


# {
#   "責務": "台帳の辞書を JSON として整形して保存する",
#   "処理": ["親フォルダが無ければ作る", "インデントを 2 にして UTF-8 で書く"],
#   "引数": {"path": "保存先のパス", "data": "保存する台帳の辞書"},
#   "戻り値": "なし",
#   "副作用": "ファイルを上書きする"
# }
def save_ledger(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


# {
#   "責務": "台帳の辞書が件数と項目の規則を満たすかを調べ、違反の理由を並べる",
#   "処理": [
#     "各項目が辞書で、id が文字列、kind が 7 種類のどれかを確かめる",
#     "同じ id が重複していないか確かめる",
#     "candidates_remaining が true なら in_progress の件数が 8 以上 12 以下か確かめる"
#   ],
#   "引数": {"data": "台帳の辞書（load_ledger の戻り値）"},
#   "戻り値": {"problems": "違反の理由の文字列リスト（空なら満たす）"}
# }
def find_problems(data):
    problems = []
    items = data["in_progress"]
    seen = set()
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            problems.append(f"{index} 番目の項目が辞書ではありません")
            continue
        item_id = item.get("id")
        kind = item.get("kind")
        if not isinstance(item_id, str) or not item_id:
            problems.append(f"{index} 番目の項目の id が文字列ではありません")
        elif item_id in seen:
            problems.append(f"作業 ID が重複しています: {item_id}")
        else:
            seen.add(item_id)
        if kind not in KINDS:
            problems.append(
                f"kind が不正です: {kind!r}（使えるのは {'、'.join(KINDS)}）"
            )
    count = len(items)
    if data["candidates_remaining"]:
        if count < MIN_BATCH:
            problems.append(
                f"並列バッチが {count} 件です（{MIN_BATCH} 件以上が必要。不足 {MIN_BATCH - count} 件）"
            )
        elif count > MAX_BATCH:
            problems.append(
                f"並列バッチが {count} 件です（{MAX_BATCH} 件以下にする。超過 {count - MAX_BATCH} 件）"
            )
    return problems


# {
#   "責務": "台帳ファイルを読んで規則違反を一覧にする。フックからも呼ばれる",
#   "処理": ["load_ledger で読む", "読めなければそのエラーを 1 件として返す", "読めたら find_problems で調べる"],
#   "引数": {"path": "台帳ファイルのパス"},
#   "戻り値": {"problems": "違反の理由の文字列リスト（空なら満たす）"}
# }
def check_ledger(path):
    try:
        data = load_ledger(path)
    except ValueError as exc:
        return [str(exc)]
    return find_problems(data)


# {
#   "責務": "作業を台帳の in_progress に追加する",
#   "処理": ["kind が 7 種類のどれかを確かめる", "同じ id が無いか確かめる", "項目を追加して保存する"],
#   "引数": {"path": "台帳ファイルのパス", "item_id": "作業 ID", "kind": "作業の種類", "ref": "PR 番号や Issue 番号などの参照"},
#   "戻り値": "なし",
#   "エラー": "kind が不正、または id が重複していれば ValueError",
#   "副作用": "台帳ファイルを書き換える"
# }
def add_item(path, item_id, kind, ref):
    if kind not in KINDS:
        raise ValueError(f"kind が不正です: {kind!r}（使えるのは {'、'.join(KINDS)}）")
    data = load_ledger(path)
    if any(
        isinstance(item, dict) and item.get("id") == item_id
        for item in data["in_progress"]
    ):
        raise ValueError(f"作業 ID が既にあります: {item_id}")
    data["in_progress"].append({"id": item_id, "kind": kind, "ref": ref})
    save_ledger(path, data)


# {
#   "責務": "完了した作業を台帳の in_progress から削除する",
#   "処理": ["同じ id の項目を探す", "見つからなければエラー", "見つかれば削除して保存する"],
#   "引数": {"path": "台帳ファイルのパス", "item_id": "完了した作業 ID"},
#   "戻り値": "なし",
#   "エラー": "id が無ければ ValueError",
#   "副作用": "台帳ファイルを書き換える"
# }
def done_item(path, item_id):
    data = load_ledger(path)
    rest = [
        item
        for item in data["in_progress"]
        if not (isinstance(item, dict) and item.get("id") == item_id)
    ]
    if len(rest) == len(data["in_progress"]):
        raise ValueError(f"作業 ID が台帳にありません: {item_id}")
    data["in_progress"] = rest
    save_ledger(path, data)


# {
#   "責務": "コマンドラインの引数を解釈し、サブコマンドを実行する",
#   "処理": ["check / add / done を振り分ける", "エラーは標準エラーに出して 1 を返す"],
#   "引数": {"argv": "コマンドライン引数のリスト（None なら sys.argv）"},
#   "戻り値": {"code": "終了コード（0 は成功、1 は失敗）"}
# }
def main(argv=None):
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--ledger", default=str(DEFAULT_LEDGER), help="台帳ファイルのパス"
    )
    parser = argparse.ArgumentParser(description="並列バッチの台帳を扱う")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check", parents=[common], help="台帳が規則を満たすか検査する")
    add = sub.add_parser("add", parents=[common], help="作業を追加する")
    add.add_argument("item_id", metavar="ID")
    add.add_argument("kind", metavar="KIND")
    add.add_argument("ref", metavar="REF")
    done = sub.add_parser("done", parents=[common], help="作業を完了して削除する")
    done.add_argument("item_id", metavar="ID")
    args = parser.parse_args(argv)

    try:
        if args.command == "check":
            problems = check_ledger(args.ledger)
            if problems:
                for problem in problems:
                    print(problem, file=sys.stderr)
                return 1
            print("ok")
            return 0
        if args.command == "add":
            add_item(args.ledger, args.item_id, args.kind, args.ref)
            return 0
        done_item(args.ledger, args.item_id)
        return 0
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
