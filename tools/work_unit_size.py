"""作業単位の更新量（追加＋削除の行数）を測り、目安(5000行)との差を表示する。

使い方: python tools/work_unit_size.py [基準のgitリビジョン]
既定の基準は origin/main。作業ツリーの未コミット変更も含めて数える。
目安に届かなくても終了コードは0（報告用。判断は作業者が行う）。
"""

import subprocess
import sys

TARGET_LINES = 5000


# {"責務": "基準から作業ツリーまでの追加・削除行数を数える", "処理": ["git diff --numstatを読む", "バイナリ(-)は数えない", "追加と削除を合計する"], "引数": ["base: 基準のgitリビジョン"], "戻り値": ["(追加, 削除, ファイル数)"], "副作用": ["gitを実行する"], "エラー": ["gitが失敗したら例外をそのまま出す"]}
def measure(base):
    output = subprocess.run(
        ["git", "diff", "--numstat", base],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    added = deleted = files = 0
    for line in output.splitlines():
        parts = line.split("\t")
        if len(parts) != 3 or parts[0] == "-":
            continue
        added += int(parts[0])
        deleted += int(parts[1])
        files += 1
    return added, deleted, files


# {"責務": "更新量を表示し、目安との差を報告する", "処理": ["基準を決める", "測る", "目安との差を表示する"], "引数": ["argv: コマンドライン引数"], "戻り値": ["終了コード(常に0)"], "副作用": ["標準出力へ報告を書く"], "エラー": []}
def main(argv):
    base = argv[1] if len(argv) > 1 else "origin/main"
    added, deleted, files = measure(base)
    total = added + deleted
    gap = TARGET_LINES - total
    print(f"基準: {base}")
    print(f"ファイル {files} 件、追加 {added} 行、削除 {deleted} 行、合計 {total} 行")
    if gap > 0:
        print(f"目安 {TARGET_LINES} 行に {gap} 行不足")
    else:
        print(f"目安 {TARGET_LINES} 行を {-gap} 行超過")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
