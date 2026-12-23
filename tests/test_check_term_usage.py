"""用語の使用検査(tools/check_term_usage.py)の回帰テスト。"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import check_term_usage as terms_check  # noqa: E402

GLOSSARY = [{"canonical": "パーサー", "forbidden": ["パーサ"], "note": "テスト用"}]


# {"責務": "テスト用の一時リポジトリに、用語一覧と文書を作る", "処理": ["tools/ に用語一覧をJSONで書く", "doc/ に文書を書く"], "引数": ["root: 一時リポジトリのルート", "text: 文書の本文", "glossary: 用語一覧(Pythonの値)"], "戻り値": ["文書のPath"], "副作用": ["ファイルを作る"], "エラー": ["なし"]}
def make_repo(root, text, glossary=GLOSSARY):
    tools = root / "tools"
    tools.mkdir(parents=True, exist_ok=True)
    (tools / "glossary_terms.json").write_text(
        json.dumps(glossary, ensure_ascii=False), encoding="utf-8"
    )
    doc = root / "doc" / "a.md"
    doc.parent.mkdir(parents=True, exist_ok=True)
    doc.write_text(text, encoding="utf-8")
    return doc


# {"責務": "禁止表記を含む文書が FAIL になり、終了コード1を返すことを確かめる", "処理": ["禁止表記を含む文書を一時リポジトリに作る", "検査を実行する", "FAIL行の内容と終了コードを確かめる"], "引数": ["tmp_path: 一時ディレクトリ", "capsys: 標準出力の取得"], "戻り値": ["なし"], "副作用": ["なし"], "エラー": ["なし"]}
def test_forbidden_term_is_reported(tmp_path, capsys):
    make_repo(tmp_path, "# 見出し\n\nパーサを直す。\n")
    assert terms_check.main(["x", str(tmp_path)]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "FAIL doc/a.md:3 パーサ -> パーサー"
    ]


# {"責務": "禁止表記を含まない文書が ok になり、終了コードを0にすることを確かめる", "処理": ["正しい表記だけの文書を作る", "検査を実行する", "ok行の件数を確かめる"], "引数": ["tmp_path: 一時ディレクトリ", "capsys: 標準出力の取得"], "戻り値": ["なし"], "副作用": ["なし"], "エラー": ["なし"]}
def test_canonical_only_is_ok(tmp_path, capsys):
    make_repo(tmp_path, "パーサーを直す。\n")
    assert terms_check.main(["x", str(tmp_path)]) == 0
    assert capsys.readouterr().out.strip() == "ok files=1 terms=1"


# {"責務": "コードブロックの中の禁止表記は対象外になることを確かめる", "処理": ["``` と ~~~ の中に禁止表記を書く", "検査を実行する", "違反が出ないことを確かめる"], "引数": ["tmp_path: 一時ディレクトリ"], "戻り値": ["なし"], "副作用": ["なし"], "エラー": ["なし"]}
def test_code_block_is_skipped(tmp_path):
    text = "```\nパーサ\n```\n\n~~~\nパーサ\n~~~\n"
    make_repo(tmp_path, text)
    assert terms_check.main(["x", str(tmp_path)]) == 0


# {"責務": "引用符の中の禁止表記は対象外になることを確かめる", "処理": ["「」・『』・“”・ASCIIの二重引用符の中に禁止表記を書く", "引用符の外に出た禁止表記は違反になることを確かめる"], "引数": ["tmp_path: 一時ディレクトリ"], "戻り値": ["なし"], "副作用": ["なし"], "エラー": ["なし"]}
def test_quoted_term_is_skipped(tmp_path):
    make_repo(tmp_path, '「パーサ」『パーサ』“パーサ”"パーサ"\n')
    assert terms_check.main(["x", str(tmp_path)]) == 0
    make_repo(tmp_path, "「パーサ」と パーサ\n")
    assert terms_check.main(["x", str(tmp_path)]) == 1


# {"責務": "正しい表記の一部として現れる禁止表記を違反にしないことを確かめる", "処理": ["「パーサー」を含む文書を作る", "違反が出ないことを確かめる"], "引数": ["tmp_path: 一時ディレクトリ"], "戻り値": ["なし"], "副作用": ["なし"], "エラー": ["なし"]}
def test_canonical_containing_forbidden_is_not_flagged(tmp_path):
    make_repo(tmp_path, "パーサーとパーサーの説明\n")
    assert terms_check.main(["x", str(tmp_path)]) == 0


# {"責務": "用語一覧の形式が不正なら終了コード2を返すことを確かめる", "処理": ["JSONとして壊れた用語一覧を作る", "形式違反の用語一覧を作る", "どちらも終了コード2になることを確かめる"], "引数": ["tmp_path: 一時ディレクトリ"], "戻り値": ["なし"], "副作用": ["なし"], "エラー": ["なし"]}
def test_invalid_glossary_returns_2(tmp_path):
    make_repo(tmp_path, "本文\n")
    (tmp_path / "tools" / "glossary_terms.json").write_text("[{", encoding="utf-8")
    assert terms_check.main(["x", str(tmp_path)]) == 2
    make_repo(tmp_path, "本文\n", glossary=[{"canonical": "A", "forbidden": "B"}])
    assert terms_check.main(["x", str(tmp_path)]) == 2
    make_repo(tmp_path, "本文\n", glossary=[{"canonical": "A", "forbidden": ["A"]}])
    assert terms_check.main(["x", str(tmp_path)]) == 2
