"""doc/ 配下の Markdown に、用語一覧の禁止表記が出ていないかを検査する。

使い方: python tools/check_term_usage.py [リポジトリのルート]
用語一覧は tools/glossary_terms.json。形式は [{"canonical": "正しい表記", "forbidden": ["禁止表記", ...], "note": "任意"}]。
対象は doc/ 配下のすべての *.md。
次の出現は対象外にする。
1. コードブロック(```か~~~で囲まれた部分)の中。
2. 引用符(「」・『』・“”・"")の中。
正しい表記の一部として現れる禁止表記(例: 「パーサー」の中の「パーサ」)は違反にしない。
終了コード: 0(問題なし)、1(禁止表記あり)、2(用語一覧の形式が不正)。
"""

import json
import re
import sys
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parents[1]
GLOSSARY = Path("tools") / "glossary_terms.json"
# コードブロックの開始・終了を表す行頭の記号。
FENCE = re.compile(r"^\s*(```|~~~)")
# 対象外にする引用符の中(「」・『』・“”・ASCIIの二重引用符)。
QUOTED = re.compile(r"「[^」]*」|『[^』]*』|“[^”]*”|\"[^\"]*\"")
ALLOWED_KEYS = {"canonical", "forbidden", "note"}


class GlossaryError(ValueError):
    """用語一覧の形式が不正なことを表す例外。"""


# {"責務": "1つの文字列の中で、部分文字列の出現する位置をすべて求める", "処理": ["先頭から順に探す", "見つかった位置を一覧に入れ、1つ後ろから探し直す"], "引数": ["text: 検査する文字列", "part: 探す部分文字列(空でないこと)"], "戻り値": ["出現位置(先頭からの0始まり)の一覧"], "副作用": ["なし"], "エラー": ["見つからなければ空の一覧を返す"]}
def occurrences(text, part):
    found = []
    start = text.find(part)
    while start != -1:
        found.append(start)
        start = text.find(part, start + 1)
    return found


# {"責務": "用語一覧のJSONを読み、形式を検査して用語の一覧にする", "処理": ["ファイルを読み、JSONとして解釈する", "各要素が canonical・forbidden・note だけを持つか確かめる", "canonical は空でない文字列、forbidden は空でない文字列の配列であるか確かめる", "正しい表記と禁止表記が同じでないか確かめる"], "引数": ["path: 用語一覧のJSONファイルのPath"], "戻り値": ["用語の一覧(各要素は canonical・forbidden・note の辞書)"], "副作用": ["ファイルを読む"], "エラー": ["読めない・JSONとして不正・形式が違う場合は GlossaryError を送出する"]}
def load_glossary(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise GlossaryError(f"{path} を読めません: {error}") from error
    if not isinstance(data, list):
        raise GlossaryError("トップレベルは配列である必要があります")
    terms = []
    for index, entry in enumerate(data):
        where = f"要素 {index}"
        if not isinstance(entry, dict):
            raise GlossaryError(f"{where} はオブジェクトである必要があります")
        unknown = set(entry) - ALLOWED_KEYS
        if unknown:
            raise GlossaryError(f"{where} に未知のキーがあります: {sorted(unknown)}")
        canonical = entry.get("canonical")
        forbidden = entry.get("forbidden")
        note = entry.get("note", "")
        if not isinstance(canonical, str) or canonical == "":
            raise GlossaryError(f"{where} の canonical は空でない文字列にしてください")
        if (
            not isinstance(forbidden, list)
            or not forbidden
            or not all(isinstance(item, str) and item != "" for item in forbidden)
        ):
            raise GlossaryError(
                f"{where} の forbidden は空でない文字列の配列にしてください"
            )
        if not isinstance(note, str):
            raise GlossaryError(f"{where} の note は文字列にしてください")
        if canonical in forbidden:
            raise GlossaryError(f"{where} の forbidden に正しい表記と同じ語があります")
        terms.append({"canonical": canonical, "forbidden": forbidden, "note": note})
    return terms


# {"責務": "1行の中で、禁止表記の出現を正しい表記と照らして違反の一覧にする", "処理": ["引用符の中を同じ長さの空白に置き換える", "正しい表記の出現範囲を求める", "各禁止表記の出現を探し、正しい表記の範囲に完全に含まれるものは除く", "残りを違反として位置つきで返す"], "引数": ["line: 文書の1行", "terms: 用語の一覧"], "戻り値": ["(位置, 禁止表記, 正しい表記)の一覧。位置は行内の0始まり"], "副作用": ["なし"], "エラー": ["なし"]}
def find_in_line(line, terms):
    masked = QUOTED.sub(lambda match: " " * len(match.group(0)), line)
    hits = []
    for term in terms:
        canonical = term["canonical"]
        canonical_spans = [
            (start, start + len(canonical)) for start in occurrences(masked, canonical)
        ]
        for forbidden in term["forbidden"]:
            for start in occurrences(masked, forbidden):
                end = start + len(forbidden)
                covered = any(cs <= start and end <= ce for cs, ce in canonical_spans)
                if not covered:
                    hits.append((start, forbidden, canonical))
    return sorted(hits)


# {"責務": "1つの文書の本文を検査し、禁止表記の違反を行番号つきで返す", "処理": ["行ごとに読み、コードブロックの内側を飛ばす", "各行を用語の一覧で検査する", "違反を(行番号, 位置, 禁止表記, 正しい表記)として集める"], "引数": ["text: 文書の本文", "terms: 用語の一覧"], "戻り値": ["違反の一覧。各要素は(行番号, 禁止表記, 正しい表記)"], "副作用": ["なし"], "エラー": ["違反が無ければ空の一覧を返す"]}
def scan_text(text, terms):
    violations = []
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), start=1):
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for _start, forbidden, canonical in find_in_line(line, terms):
            violations.append((lineno, forbidden, canonical))
    return violations


# {"責務": "検査対象の文書ファイル一覧を集める", "処理": ["doc/ 配下の *.md を再帰的に集める", "ファイルだけを残す", "ソートして返す"], "引数": ["root: リポジトリのルート"], "戻り値": ["検査対象のPathの一覧"], "副作用": ["ディレクトリを読む"], "エラー": ["doc/ が無ければ空の一覧を返す"]}
def target_files(root):
    doc = root / "doc"
    if not doc.is_dir():
        return []
    return sorted(path for path in doc.rglob("*.md") if path.is_file())


# {"責務": "全対象文書を検査し、違反を表示して終了コードを返す", "処理": ["用語一覧を読み、形式が不正なら終了コード2を返す", "対象の文書を順に読み、禁止表記を検査する", "違反をFAIL行として標準出力へ並べる", "違反が無ければ文書数と用語数を表示する"], "引数": ["argv: 引数の列(先頭はスクリプト名、省略可。2番目はリポジトリのルート)"], "戻り値": ["終了コード(0: 問題なし、1: 禁止表記あり、2: 用語一覧の形式が不正)"], "副作用": ["ファイルを読む", "標準出力へ報告を書く", "形式が不正な時は標準エラーへ理由を書く"], "エラー": ["用語一覧の形式が不正な時は、検査せず終了コード2を返す"]}
def main(argv):
    root = Path(argv[1]) if len(argv) > 1 else DEFAULT_ROOT
    try:
        terms = load_glossary(root / GLOSSARY)
    except GlossaryError as error:
        print(f"用語一覧の形式が不正です: {error}", file=sys.stderr)
        return 2
    files = target_files(root)
    violations = 0
    for path in files:
        text = path.read_text(encoding="utf-8")
        name = path.relative_to(root).as_posix()
        for lineno, forbidden, canonical in scan_text(text, terms):
            print(f"FAIL {name}:{lineno} {forbidden} -> {canonical}")
            violations += 1
    if violations:
        return 1
    print(f"ok files={len(files)} terms={len(terms)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
