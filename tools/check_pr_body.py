"""PR本文がリポジトリのPRテンプレートの見出し(## で始まる行)をすべて含むかを検査する。

使い方: python tools/check_pr_body.py FILE [リポジトリのルート]
テンプレートは次の順に探し、最初に見つかったものを使う。
1. .github/pull_request_template.md
2. .github/PULL_REQUEST_TEMPLATE.md
3. PULL_REQUEST_TEMPLATE.md
4. docs/PULL_REQUEST_TEMPLATE.md
テンプレート内の指示文(見出し以外の行)は使わない。見出しの順序は問わない。
結果は次のとおり。
- 見出しがすべてそろう: "ok headings=N" と終了コード0。
- 足りない見出しがある: 見出しごとに "FAIL missing: <見出し>" と終了コード1。
- テンプレートが無い: "skip no template" と終了コード0。
"""

import sys
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parents[1]

# 探す順に並べたPRテンプレートの相対パス。
TEMPLATE_CANDIDATES = [
    ".github/pull_request_template.md",
    ".github/PULL_REQUEST_TEMPLATE.md",
    "PULL_REQUEST_TEMPLATE.md",
    "docs/PULL_REQUEST_TEMPLATE.md",
]


# {"責務": "テンプレート候補のうち最初に存在するファイルを探す", "処理": ["候補の順に存在を確認する", "最初に見つかったパスを返す"], "引数": ["root: リポジトリのルート(Path)"], "戻り値": ["テンプレートのPath、無ければNone"], "副作用": ["ファイルの存在を確認する"], "エラー": []}
def find_template(root):
    for relative in TEMPLATE_CANDIDATES:
        path = root / relative
        if path.is_file():
            return path
    return None


# {"責務": "Markdownの行が見出し(## で始まる行)かを判定する", "処理": ["先頭の空白を除く", "'## ' で始まるかを判定する"], "引数": ["line: 1行の文字列"], "戻り値": ["見出しなら正規化した行(前後の空白を除いた文字列)、違えばNone"], "副作用": [], "エラー": []}
def heading_of(line):
    text = line.strip()
    if text.startswith("## "):
        return text
    return None


# {"責務": "テンプレート文書から見出し(## で始まる行)を順序どおりに集める", "処理": ["各行を見出し判定する", "重複を除いて出現順に並べる"], "引数": ["text: テンプレートの全文"], "戻り値": ["見出し文字列のリスト"], "副作用": [], "エラー": []}
def template_headings(text):
    headings = []
    for line in text.splitlines():
        heading = heading_of(line)
        if heading is not None and heading not in headings:
            headings.append(heading)
    return headings


# {"責務": "PR本文がテンプレートの見出しをすべて含むかを判定する", "処理": ["本文の見出しを集める", "テンプレートの見出しのうち本文に無いものを集める"], "引数": ["body: PR本文の全文", "headings: テンプレートの見出しリスト"], "戻り値": ["不足している見出しのリスト(順序どおり)"], "副作用": [], "エラー": []}
def missing_headings(body, headings):
    present = {heading_of(line) for line in body.splitlines()}
    return [heading for heading in headings if heading not in present]


# {"責務": "PR本文ファイルをテンプレートの見出しで検査し、結果を表示する", "処理": ["テンプレートを探す", "無ければskipして終了する", "本文を読み、不足見出しを表示する"], "引数": ["argv: コマンドライン引数(argv[1]が本文のファイル、argv[2]が任意のルート)"], "戻り値": ["終了コード(0: そろう/skip、1: 不足あり、2: 使い方の誤り)"], "副作用": ["標準出力へ結果を書く", "本文ファイルを読む"], "エラー": ["本文ファイルが無い、または引数が無い場合は標準エラーに出して終了コード2"]}
def main(argv):
    if len(argv) < 2:
        print("使い方: python tools/check_pr_body.py FILE", file=sys.stderr)
        return 2
    root = Path(argv[2]) if len(argv) > 2 else DEFAULT_ROOT
    template = find_template(root)
    if template is None:
        print("skip no template")
        return 0
    body_path = Path(argv[1])
    if not body_path.is_file():
        print(f"本文のファイルが見つかりません: {body_path}", file=sys.stderr)
        return 2
    headings = template_headings(template.read_text(encoding="utf-8"))
    body = body_path.read_text(encoding="utf-8")
    missing = missing_headings(body, headings)
    if missing:
        for heading in missing:
            print(f"FAIL missing: {heading}")
        return 1
    print(f"ok headings={len(headings)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
