"""Markdown文書の目次(見出しレベル2〜4)を生成し、<!-- toc --> ブロックの差分を検査する。

使い方:
  python tools/doc_toc.py FILE          目次をMarkdownの箇条書きで表示する
  python tools/doc_toc.py --check FILE  <!-- toc --> ブロックが古ければ終了コード1
ブロックは <!-- toc --> と <!-- /toc --> で囲む。フェンス付きコードブロック内の見出しは無視する。
アンカーはGitHub風(小文字化、句読点除去(- と _ は残す)、空白を - に置換、日本語は残す)。
"""

import argparse
import re
import sys
from pathlib import Path

START_MARKER = "<!-- toc -->"
END_MARKER = "<!-- /toc -->"
MIN_LEVEL = 2
MAX_LEVEL = 4

HEADING_PATTERN = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$")
FENCE_PATTERN = re.compile(r"^ {0,3}(`{3,}|~{3,})")


# {"責務": "見出しの行からアンカーを作る(GitHub風)", "処理": ["小文字化する", "\\w、-、空白以外を除去する", "空白を-に置換する"], "引数": ["title: 見出しの文字列"], "戻り値": ["アンカー文字列(重複の接尾辞は含まない)"], "副作用": [], "エラー": []}
def make_anchor(title):
    lowered = title.lower()
    # \w は日本語・英数字・_ を含むため、日本語は残り、句読点は除去される。
    kept = re.sub(r"[^\w\- ]", "", lowered)
    return kept.replace(" ", "-")


# {"責務": "本文から見出し(レベル2〜4)を順に抜き出す。フェンス内は除外する", "処理": ["行ごとに フェンスの開始・終了を追跡する", "フェンス外のATX見出しを判定する", "レベルが2〜4のものだけ残す"], "引数": ["text: Markdown本文"], "戻り値": ["(レベル, 見出し文字列, アンカー) のリスト。同名アンカーは -1, -2 を付ける"], "副作用": [], "エラー": []}
def build_toc(text):
    entries = []
    seen = {}
    fence_char = None
    fence_len = 0
    for line in text.splitlines():
        # フェンス内は見出しとして扱わない。閉じは同じ文字で開きより長い以上のもの。
        fence = FENCE_PATTERN.match(line)
        if fence_char is not None:
            marker = fence.group(1) if fence else ""
            if marker and marker[0] == fence_char and len(marker) >= fence_len:
                fence_char = None
            continue
        if fence:
            fence_char = fence.group(1)[0]
            fence_len = len(fence.group(1))
            continue
        match = HEADING_PATTERN.match(line)
        if not match:
            continue
        level = len(match.group(1))
        title = match.group(2).strip()
        if not (MIN_LEVEL <= level <= MAX_LEVEL) or not title:
            continue
        base = make_anchor(title)
        # GitHubと同様に、同じアンカーの2個目以降へ -1, -2 ... を付ける。
        count = seen.get(base, 0)
        seen[base] = count + 1
        anchor = base if count == 0 else f"{base}-{count}"
        entries.append((level, title, anchor))
    return entries


# {"責務": "目次のエントリを入れ子の箇条書きMarkdownに変換する", "処理": ["最小レベルを基準にインデントを決める", "各項目を '  - [見出し](#アンカー)' 形式にする"], "引数": ["entries: build_tocの戻り値"], "戻り値": ["改行区切りのMarkdown文字列(エントリが無ければ空文字)"], "副作用": [], "エラー": []}
def render_toc(entries):
    if not entries:
        return ""
    base_level = min(level for level, _, _ in entries)
    lines = []
    for level, title, anchor in entries:
        indent = "  " * (level - base_level)
        lines.append(f"{indent}- [{title}](#{anchor})")
    return "\n".join(lines)


# {"責務": "<!-- toc --> ブロックの本文が現在の目次と一致するか検査する", "処理": ["開始マーカーの行を探す", "終了マーカーまでを本文として取り出す", "目次を再生成して比較する(前後の空白は無視)"], "引数": ["text: Markdown本文"], "戻り値": ["(ブロックがあるか, 一致するか) の組"], "副作用": [], "エラー": ["開始マーカーはあるが終了マーカーが無い場合は ValueError"]}
def check_toc_block(text):
    lines = text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if line.strip() == START_MARKER:
            start = index
            break
    if start is None:
        return False, True
    end = None
    for index in range(start + 1, len(lines)):
        if lines[index].strip() == END_MARKER:
            end = index
            break
    if end is None:
        raise ValueError(f"終了マーカー {END_MARKER} がありません")
    current = "\n".join(lines[start + 1 : end]).strip()
    expected = render_toc(build_toc(text)).strip()
    return True, current == expected


# {"責務": "コマンドラインを解析して目次の表示または検査を行う", "処理": ["引数を解析する", "--check なら検査して結果の終了コードを返す", "そうでなければ目次を標準出力へ表示する"], "引数": ["argv: スクリプト名を除いたコマンドライン引数(省略時はsys.argv[1:])"], "戻り値": ["終了コード(0: 正常, 1: 検査で不一致)"], "副作用": ["ファイルを読む", "標準出力・標準エラーへ書く"], "エラー": ["ファイルが読めない場合はOSErrorを送出する"]}
def main(argv=None):
    parser = argparse.ArgumentParser(description="Markdownの目次を表示・検査する")
    parser.add_argument("file", help="対象のMarkdownファイル")
    parser.add_argument(
        "--check",
        action="store_true",
        help="<!-- toc --> ブロックが現在の目次と違えば終了コード1",
    )
    args = parser.parse_args(argv)
    text = Path(args.file).read_text(encoding="utf-8")
    if args.check:
        try:
            has_block, matches = check_toc_block(text)
        except ValueError as error:
            print(f"{args.file}: {error}", file=sys.stderr)
            return 1
        if has_block and not matches:
            print(
                f"{args.file}: <!-- toc --> ブロックが古くなっています", file=sys.stderr
            )
            return 1
        return 0
    output = render_toc(build_toc(text))
    if output:
        print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
