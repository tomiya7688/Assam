#!/usr/bin/env python3
"""古くなったリモートブランチの削除候補を一覧表示する。削除は行わない。"""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path

# リモート名と判定の基準ブランチ
REMOTE = "origin"
BASE = "origin/main"
# 削除候補から常に外すブランチ（参照先の HEAD と基準ブランチ）
PROTECTED = frozenset({"origin/HEAD", "origin/main"})


# {"責務": "git コマンドを実行して標準出力を文字列で返す", "処理": ["git に引数を渡して実行する", "標準出力をそのまま返す"], "引数": {"args": "git に渡すサブコマンドと引数のリスト", "cwd": "実行するリポジトリのパス"}, "戻り値": ["git の標準出力文字列"], "副作用": ["なし（読み取り専用のコマンドのみ渡すこと）"], "エラー": {"CalledProcessError": "git が非0で終了した場合"}, "補足": ["ネットワークへ接続しない（for-each-ref と branch --merged はローカル参照のみを読む）"]}
def _run_git(args: list[str], cwd: Path) -> str:
    # git を実行し、失敗時は例外をそのまま上へ伝える
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


# {"責務": "改行区切りの参照名テキストを重複なしの一覧にする", "処理": ["行ごとに前後の空白を除く", "空行を捨てる", "出現順を保ったまま重複を除く"], "引数": {"text": "改行区切りの参照名テキスト"}, "戻り値": ["参照名の一覧（出現順）"], "副作用": ["なし"], "エラー": {}, "補足": ["git for-each-ref の出力と --refs-file の内容の両方に使う"]}
def parse_refs(text: str) -> list[str]:
    seen: set[str] = set()
    refs: list[str] = []
    for line in text.splitlines():
        name = line.strip()
        # 空行は無視する
        if not name or name in seen:
            continue
        seen.add(name)
        refs.append(name)
    return refs


# {"責務": "テスト用の参照名ファイルを読み込む", "処理": ["UTF-8 のテキストを読む", "parse_refs で一覧にする"], "引数": {"path": "参照名を1行ずつ書いたファイル"}, "戻り値": ["参照名の一覧"], "副作用": ["ファイルを読み取るのみ"], "エラー": {"OSError": "ファイルを開けない場合"}, "補足": []}
def read_refs_file(path: Path) -> list[str]:
    return parse_refs(path.read_text(encoding="utf-8"))


# {"責務": "リモートブランチの参照名一覧を git for-each-ref から取得する", "処理": ["refs/remotes/origin 配下の短い参照名を列挙する", "parse_refs で一覧にする"], "引数": {"repo": "リポジトリのパス"}, "戻り値": ["リモート参照名の一覧"], "副作用": ["なし（読み取りのみ）"], "エラー": {"CalledProcessError": "git の実行に失敗した場合"}, "補足": ["ローカルの remote-tracking 参照のみを見る"]}
def list_remote_refs(repo: Path) -> list[str]:
    output = _run_git(
        ["for-each-ref", "--format=%(refname:short)", f"refs/remotes/{REMOTE}"],
        repo,
    )
    return parse_refs(output)


# {"責務": "基準ブランチにマージ済みのリモートブランチ集合を git branch から取得する", "処理": ["git branch -r --merged origin/main を実行する", "結果を集合にする"], "引数": {"repo": "リポジトリのパス"}, "戻り値": ["マージ済み参照名の集合"], "副作用": ["なし（読み取りのみ）"], "エラー": {"CalledProcessError": "git の実行に失敗した場合（基準ブランチが無い場合を含む）"}, "補足": ["ローカルの参照だけで判定し、ネットワークへ接続しない"]}
def list_merged_refs(repo: Path) -> set[str]:
    output = _run_git(
        ["branch", "-r", "--merged", BASE, "--format=%(refname:short)"],
        repo,
    )
    return set(parse_refs(output))


# {"責務": "--keep で指定された名前を origin/ 付きも含めた集合にする", "処理": ["各名前の前後の空白を除く", "名前そのものを集合に入れる", "origin/ で始まらない名前は origin/ 付きも入れる"], "引数": {"keep": "--keep で指定された名前の一覧"}, "戻り値": ["保護する参照名の集合"], "副作用": ["なし"], "エラー": {}, "補足": ["feat/x と origin/feat/x のどちらで指定しても一致させる"]}
def normalize_keep(keep: Iterable[str]) -> set[str]:
    names: set[str] = set()
    for raw in keep:
        name = raw.strip()
        if not name:
            continue
        names.add(name)
        # 接頭辞なしの指定も origin/ 付きの参照と一致させる
        if not name.startswith(f"{REMOTE}/"):
            names.add(f"{REMOTE}/{name}")
    return names


# {"責務": "リモートブランチを保持・削除候補・未マージに分類する", "処理": ["保護対象（origin/HEAD・origin/main）と keep 指定に当たるものを keep へ入れる", "マージ済みのものを delete_candidates へ入れる", "残りを unmerged へ入れる"], "引数": {"branches": "リモート参照名の一覧", "merged_set": "基準ブランチにマージ済みの参照名集合", "keep": "残す参照名の一覧（--keep）"}, "戻り値": {"delete_candidates": "マージ済みで削除を検討できるブランチ", "keep": "保護・指定により残すブランチ", "unmerged": "マージされていないブランチ"}, "副作用": ["なし（入力を変更しない。削除もしない）"], "エラー": {}, "補足": ["判定の優先順は keep、マージ済み、未マージの順"]}
def classify(
    branches: Iterable[str],
    merged_set: set[str],
    keep: Iterable[str],
) -> dict[str, list[str]]:
    keep_names = normalize_keep(keep)
    result: dict[str, list[str]] = {
        "delete_candidates": [],
        "keep": [],
        "unmerged": [],
    }
    for branch in branches:
        # 保護対象と keep 指定は削除候補にしない
        if branch in PROTECTED or branch in keep_names:
            result["keep"].append(branch)
        elif branch in merged_set:
            result["delete_candidates"].append(branch)
        else:
            result["unmerged"].append(branch)
    return result


# {"責務": "分類結果を人が読める行の文章にする", "処理": ["削除候補を先頭に並べる", "保持と未マージを続けて並べる"], "引数": {"result": "classify の戻り値"}, "戻り値": ["表示用の複数行文字列"], "副作用": ["なし"], "エラー": {}, "補足": ["削除コマンドは出力しない。候補の確認は人が行う"]}
def format_report(result: dict[str, list[str]]) -> str:
    lines: list[str] = []
    lines.append("削除候補（マージ済み・保護対象外）:")
    for name in result["delete_candidates"]:
        lines.append(f"  {name}")
    lines.append("保持:")
    for name in result["keep"]:
        lines.append(f"  {name}")
    lines.append("未マージ:")
    for name in result["unmerged"]:
        lines.append(f"  {name}")
    return "\n".join(lines)


# {"責務": "コマンドラインから古いリモートブランチの候補を表示する", "処理": ["引数を読む", "参照名一覧を --refs-file または git から得る", "マージ済み集合を git から得る", "classify で分類して表示する"], "引数": {"argv": "コマンドライン引数（省略時は sys.argv）"}, "戻り値": ["終了コード（0 は成功、1 は git 失敗）"], "副作用": ["標準出力へ結果を表示する", "ブランチは削除しない"], "エラー": {"CalledProcessError": "git の実行に失敗した場合は標準エラーへ出して 1 を返す"}, "補足": ["--refs-file を使っても、マージ済み判定には git リポジトリが必要"]}
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="マージ済みのリモートブランチを削除候補として一覧表示する（削除はしない）"
    )
    parser.add_argument("--repo", default=".", help="リポジトリのパス")
    parser.add_argument(
        "--refs-file",
        type=Path,
        default=None,
        help="参照名を1行ずつ書いたファイル（省略時は git for-each-ref の結果）",
    )
    parser.add_argument(
        "--keep",
        action="append",
        default=[],
        help="残すブランチ名（複数回指定可）",
    )
    args = parser.parse_args(argv)
    repo = Path(args.repo)
    try:
        if args.refs_file is not None:
            branches = read_refs_file(args.refs_file)
        else:
            branches = list_remote_refs(repo)
        merged = list_merged_refs(repo)
    except subprocess.CalledProcessError as error:
        print(f"git の実行に失敗しました: {error}", file=sys.stderr)
        return 1
    result = classify(branches, merged, args.keep)
    print(format_report(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
