"""日本語(正本)と英語の文書の対応(ミラー)を検査する。

使い方: python tools/check_doc_mirror.py [リポジトリのルート]
検査は次の4点。
1. 対応する2つのファイルが両方とも存在する。
2. 決定ログは PRO-番号の集合が日英で一致する。
3. 設計書は見出しの数(レベル別)が日英で一致する。
4. 対応ファイルの相対リンク先が存在する(日英とも)。
問題があれば終了コード1。
"""

import re
import sys
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parents[1]

# 日本語(正本)と英語の対応。種別は "doc"(一般)、"design"(設計書)、"decision"(決定ログ)。
PAIRS = [
    ("doc/jp/README.md", "doc/en/README.md", "doc"),
    ("doc/jp/assam-core.md", "doc/en/assam-core.md", "doc"),
    ("doc/jp/C入力変換仕様.md", "doc/en/c-input-translation.md", "doc"),
    ("doc/jp/コーディングルール.md", "doc/en/coding-rules.md", "doc"),
    ("doc/jp/ターゲット対応表の書き方.md", "doc/en/target-mapping-guide.md", "doc"),
    ("doc/jp/作業別コンテキスト案内.md", "doc/en/task-context-map.md", "doc"),
    ("doc/jp/命令セット仕様.md", "doc/en/instruction-set.md", "doc"),
    ("doc/jp/提案.md", "doc/en/proposal.md", "doc"),
    ("doc/jp/開発予定.md", "doc/en/roadmap.md", "doc"),
    ("doc/jp/開発者評価ツール.md", "doc/en/developer-analysis-tools.md", "doc"),
    ("doc/jp/ワークフロー/ワークフロー.md", "doc/en/workflow.md", "doc"),
    ("doc/jp/設計/README.md", "doc/en/design/README.md", "doc"),
    ("doc/jp/設計/Core意味論.md", "doc/en/design/core-semantics.md", "design"),
    (
        "doc/jp/設計/Core文法とprofile契約.md",
        "doc/en/design/core-grammar-and-profile.md",
        "design",
    ),
    ("doc/jp/設計/ターゲット変換.md", "doc/en/design/target-translation.md", "design"),
    (
        "doc/jp/設計/ターゲット表現力.md",
        "doc/en/design/target-expressiveness.md",
        "design",
    ),
    ("doc/jp/設計/ターゲット逆変換.md", "doc/en/design/target-lifting.md", "design"),
    (
        "doc/jp/設計/レジストリとconformance.md",
        "doc/en/design/registry-and-conformance.md",
        "design",
    ),
    ("doc/jp/設計/全体設計.md", "doc/en/design/overview.md", "design"),
    ("doc/jp/設計/実装計画.md", "doc/en/design/implementation-plan.md", "design"),
    ("doc/jp/設計/段階的分解.md", "doc/en/design/staged-decomposition.md", "design"),
    ("doc/jp/設計/決定ログ.md", "doc/en/design/decision-log.md", "decision"),
    (
        "doc/jp/設計/ランタイムhelper契約.md",
        "doc/en/design/runtime-helper-contract.md",
        "design",
    ),
    ("doc/jp/設計/追加実行系.md", "doc/en/design/additional-runtimes.md", "design"),
    ("doc/jp/設計/配布と供給網.md", "doc/en/design/supply-chain.md", "design"),
    ("doc/jp/設計/Python証明書対応確認.md", "doc/en/design/python-cert-check.md", "design"),
    (
        "doc/jp/設計/機能候補100件.md",
        "doc/en/design/feature-candidates-100.md",
        "design",
    ),
]

PRO_ROW = re.compile(r"^\| (PRO-\d+) \|", re.MULTILINE)
HEADING = re.compile(r"^(#{1,6}) ", re.MULTILINE)
LINK = re.compile(r"\]\(([^)\s]+)\)")


# {"責務": "文書の決定ログ行(PRO-番号)の集合を取り出す", "処理": ["表の行頭の PRO-番号 を正規表現で集める"], "引数": ["text: 文書の本文"], "戻り値": ["PRO-番号の集合"], "副作用": ["なし"], "エラー": ["該当が無ければ空集合を返す"]}
def pro_ids(text):
    return set(PRO_ROW.findall(text))


# {"責務": "文書の見出しをレベル別に数える", "処理": ["行頭の#の数で見出しを分類する", "レベルごとに件数を数える"], "引数": ["text: 文書の本文"], "戻り値": ["{レベル: 件数}の辞書"], "副作用": ["なし"], "エラー": ["見出しが無ければ空の辞書を返す"]}
def heading_counts(text):
    counts = {}
    for marks in HEADING.findall(text):
        counts[len(marks)] = counts.get(len(marks), 0) + 1
    return counts


# {"責務": "文書内の相対リンクのうち、存在しないファイルを列挙する", "処理": ["Markdownのリンクを集める", "外部URLとアンカーのみのものを除く", "#以降を落としてファイルとして解決する", "存在しないものを返す"], "引数": ["path: 文書のパス", "text: 文書の本文"], "戻り値": ["存在しないリンク先の一覧"], "副作用": ["ファイルの存在を調べる"], "エラー": ["リンクが無ければ空の一覧を返す"]}
def broken_links(path, text):
    broken = []
    for target in LINK.findall(text):
        if target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        filename = target.split("#", 1)[0]
        if not filename:
            continue
        if not (path.parent / filename).exists():
            broken.append(target)
    return broken


# {"責務": "1組の対応(日本語・英語)を検査し、問題の一覧を返す", "処理": ["両方のファイルの存在を確かめる", "種別に応じて決定ログのIDか見出し数を比べる", "両方の相対リンクを確かめる"], "引数": ["root: リポジトリのルート", "jp: 日本語ファイルの相対パス", "en: 英語ファイルの相対パス", "kind: 種別"], "戻り値": ["問題の文字列の一覧(空なら問題なし)"], "副作用": ["ファイルを読む"], "エラー": ["存在しないファイルは問題として報告し、例外にしない"]}
def check_pair(root, jp, en, kind):
    problems = []
    jp_path, en_path = root / jp, root / en
    missing = [str(p) for p in (jp_path, en_path) if not p.is_file()]
    if missing:
        return [f"{jp} / {en}: 存在しないファイル {', '.join(missing)}"]
    jp_text = jp_path.read_text(encoding="utf-8")
    en_text = en_path.read_text(encoding="utf-8")
    if kind == "decision":
        only_jp = sorted(pro_ids(jp_text) - pro_ids(en_text))
        only_en = sorted(pro_ids(en_text) - pro_ids(jp_text))
        if only_jp or only_en:
            problems.append(f"{jp} / {en}: PRO番号の差 jp={only_jp} en={only_en}")
    if kind == "design" and heading_counts(jp_text) != heading_counts(en_text):
        problems.append(
            f"{jp} / {en}: 見出し数が違う jp={heading_counts(jp_text)} en={heading_counts(en_text)}"
        )
    for path, text in ((jp_path, jp_text), (en_path, en_text)):
        for target in broken_links(path, text):
            problems.append(f"{path.relative_to(root)}: 壊れたリンク {target}")
    return problems


# {"責務": "全対応を検査し、問題を表示して終了コードを返す", "処理": ["PAIRSの各組を検査する", "問題を標準出力へ並べる", "1つでも問題があれば1を返す"], "引数": ["argv: 引数の列(先頭はスクリプト名、省略可)"], "戻り値": ["終了コード(0: 問題なし、1: 問題あり)"], "副作用": ["標準出力へ報告を書く"], "エラー": ["問題はすべて報告し、例外にしない"]}
def main(argv):
    root = Path(argv[1]) if len(argv) > 1 else DEFAULT_ROOT
    problems = []
    for jp, en, kind in PAIRS:
        problems.extend(check_pair(root, jp, en, kind))
    for problem in problems:
        print(f"FAIL {problem}")
    if problems:
        return 1
    print(f"ok {len(PAIRS)} 組の文書対応に問題はありません")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
