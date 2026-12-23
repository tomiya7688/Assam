"""診断コードの説明一覧を検査する。

使い方: python tools/check_diagnostic_list.py [リポジトリのルート]
説明一覧は assam/core_tools.py の DIAGNOSTIC_EXPLANATIONS と LINT_EXPLANATIONS(dictのリテラル)。
使われているコードは、assam/ 配下の .py の文字列リテラルのうち、診断コード(core.syntax.* ・core.profile.* ・lint.*)で始まるもの。
説明一覧の辞書そのものは使用箇所に数えない。
検査は次の3点。
1. 使われているコードに説明がある。
2. 説明一覧にあるコードが、どこかで使われている。
3. 説明は空でない文字列である。
終了コード: 0(問題なし。"ok codes=N" を表示)、1(違反あり。"FAIL <code>" を表示)。
"""

import ast
import re
import sys
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parents[1]
PACKAGE = Path("assam")
TABLES = ("DIAGNOSTIC_EXPLANATIONS", "LINT_EXPLANATIONS")
# 診断コードの形式。文字列の先頭でだけ一致させる(後ろに続く英小文字・_・. は含めない)。
CODE = re.compile(r"(?:core\.(?:syntax|profile)\.[a-z_]+|lint\.[a-z_]+)(?![a-z_.])")


# {"責務": "1つの構文木から説明一覧の辞書を読み、コードと説明の対応を作る", "処理": ["代入文のうち説明一覧の名前のものを探す", "辞書のキーを文字列として読む", "値が文字列でなければ空の説明にする", "辞書の中の定数を使用箇所から除く印を集める"], "引数": ["tree: ast.Module"], "戻り値": ["(コードと説明の辞書, 除く定数のid集合)"], "副作用": [], "エラー": ["解析できない形の辞書は読まずに飛ばす"]}
def _read_tables(tree):
    listed = {}
    skip = set()
    for node in tree.body:
        if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Dict):
            continue
        names = {target.id for target in node.targets if isinstance(target, ast.Name)}
        if not names & set(TABLES):
            continue
        skip.update(id(child) for child in ast.walk(node.value))
        for key, value in zip(node.value.keys, node.value.values):
            if key is None:
                continue
            try:
                code = ast.literal_eval(key)
            except ValueError:
                continue
            text = ast.literal_eval(value) if isinstance(value, ast.Constant) else ""
            listed[code] = text if isinstance(text, str) else ""
    return listed, skip


# {"責務": "1つの構文木から、使われている診断コードを集める", "処理": ["文字列の定数を巡回する", "説明一覧の辞書の中の定数は除く", "診断コードの形式で始まるものを集める"], "引数": ["tree: ast.Module", "skip: 除く定数のid集合"], "戻り値": ["使われているコードの集合"], "副作用": [], "エラー": []}
def _used_codes(tree, skip):
    used = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
            continue
        if id(node) in skip:
            continue
        match = CODE.match(node.value)
        if match:
            used.add(match.group(0))
    return used


# {"責務": "リポジトリの説明一覧と使用箇所を集める", "処理": ["assam/ 配下の .py を順に構文木にする", "説明一覧と使用コードを集めて合わせる"], "引数": ["root: リポジトリのルート"], "戻り値": ["(コードと説明の辞書, 使われているコードの集合)"], "副作用": ["ファイルを読む"], "エラー": ["構文の誤りがあるファイルは例外になる"]}
def collect(root):
    listed = {}
    used = set()
    for path in sorted((root / PACKAGE).rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        tables, skip = _read_tables(tree)
        listed.update(tables)
        used |= _used_codes(tree, skip)
    return listed, used


# {"責務": "説明一覧と使用コードの差を、違反のコードの一覧にする", "処理": ["使われているが説明が無いコードを挙げる", "説明があるが使われていないコードを挙げる", "説明が空のコードを挙げる", "重複を除いてソートする"], "引数": ["listed: コードと説明の辞書", "used: 使われているコードの集合"], "戻り値": ["違反のコードのソート済みの一覧"], "副作用": [], "エラー": []}
def diff_codes(listed, used):
    failing = set(used) - set(listed)
    failing |= set(listed) - set(used)
    failing |= {code for code, text in listed.items() if not text.strip()}
    return sorted(failing)


# {"責務": "説明一覧を検査し、違反を表示して終了コードを返す", "処理": ["リポジトリの説明一覧と使用コードを集める", "差の違反を FAIL 行として並べる", "違反が無ければ使われているコードの数を表示する"], "引数": ["argv: 引数の列(先頭はスクリプト名、省略可。2番目はリポジトリのルート)"], "戻り値": ["終了コード(0: 問題なし、1: 違反あり)"], "副作用": ["ファイルを読む", "標準出力へ報告を書く"], "エラー": ["説明一覧が無い場合は、使われている全コードを違反にする"]}
def main(argv):
    root = Path(argv[1]) if len(argv) > 1 else DEFAULT_ROOT
    listed, used = collect(root)
    failing = diff_codes(listed, used)
    for code in failing:
        print(f"FAIL {code}")
    if failing:
        return 1
    print(f"ok codes={len(used)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
