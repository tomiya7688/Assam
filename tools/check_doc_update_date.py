"""文書の「更新日」と git 上の最終コミット日を比べる(報告のみ)。

使い方: python tools/check_doc_update_date.py [リポジトリのルート]
定義: 「更新日」は文書の git 上の最終コミット日(git log -1 --format=%cs -- <file>)とする。
文書内の「更新日: YYYY-MM-DD」の行と比べ、一致しないものを報告する。
文書は自動で書き換えない。「更新日」の行が無い文書は対象外。
終了コードは常に0(報告のみ)。git が無い、または対象が無い場合は skip を出して0を返す。
"""

import re
import subprocess
import sys
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parents[1]

# 文書内の「更新日: YYYY-MM-DD」の行。行頭から書かれたものだけを対象にする。
UPDATE_DATE = re.compile(r"^更新日: (\d{4}-\d{2}-\d{2})[ \t]*$", re.MULTILINE)


# {"責務": "文書の本文から「更新日: YYYY-MM-DD」の日付を取り出す", "処理": ["行頭の更新日の行を正規表現で探す", "最初に見つかった日付を返す"], "引数": ["text: 文書の本文"], "戻り値": ["記載の日付文字列(無ければNone)"], "副作用": ["なし"], "エラー": ["記載が無ければNoneを返し、例外にしない"]}
def recorded_date(text):
    match = UPDATE_DATE.search(text)
    return match.group(1) if match else None


# {"責務": "文書の git 上の最終コミット日を YYYY-MM-DD で得る", "処理": ["git log -1 --format=%cs で最終コミット日を取る", "出力が空なら未コミットとして None を返す"], "引数": ["root: リポジトリのルート", "relative: ルートからの文書の相対パス"], "戻り値": ["最終コミット日の文字列(履歴が無ければ空文字、git が使えなければ None)"], "副作用": ["git のプロセスを起動する"], "エラー": ["git の実行に失敗したら None を返し、例外にしない"]}
def last_commit_date(root, relative):
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "log", "-1", "--format=%cs", "--", relative],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip()


# {"責務": "doc/ 配下の .md を検査し、記載日と最終コミット日の差を列挙する", "処理": ["doc/ 配下の .md を並べる", "更新日の行がある文書だけ最終コミット日と比べる", "差のある文書を DIFF として表示する", "件数を集計して ok 行を表示する"], "引数": ["root: リポジトリのルート"], "戻り値": ["報告した差の件数(skip の場合は -1)"], "副作用": ["文書を読む", "git のプロセスを起動する", "標準出力へ報告を書く"], "エラー": ["git が無い、または対象が無い場合は skip を出して -1 を返す"]}
def run_check(root):
    doc_dir = root / "doc"
    files = sorted(doc_dir.rglob("*.md")) if doc_dir.is_dir() else []
    if not files:
        print("skip 対象の文書がありません")
        return -1
    checked = 0
    diffs = 0
    for path in files:
        text = path.read_text(encoding="utf-8")
        recorded = recorded_date(text)
        if recorded is None:
            continue
        checked += 1
        relative = path.relative_to(root).as_posix()
        latest = last_commit_date(root, relative)
        if latest is None:
            print(f"skip git が使えません: {relative}")
            return -1
        if latest == "":
            latest = "未コミット"
        if latest != recorded:
            diffs += 1
            print(f"DIFF {relative} 記載={recorded} 最終更新={latest}")
    print(f"ok files={len(files)} checked={checked} diff={diffs}")
    return diffs


# {"責務": "検査を実行し、終了コードを返す(報告のみのため常に0)", "処理": ["引数からリポジトリのルートを決める", "run_check で検査する", "skip の場合も終了コードは0にする"], "引数": ["argv: 引数の列(先頭はスクリプト名、省略可)"], "戻り値": ["終了コード(常に0)"], "副作用": ["標準出力へ報告を書く"], "エラー": ["例外にせず、報告だけを行う"]}
def main(argv):
    root = Path(argv[1]) if len(argv) > 1 else DEFAULT_ROOT
    run_check(root)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
