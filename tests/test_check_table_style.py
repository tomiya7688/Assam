"""表の文体検査(tools/check_table_style.py)の回帰テスト。"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import check_table_style as tables  # noqa: E402


# {"責務": "テスト用に doc/ 配下の文書ファイルを作る", "処理": ["必要な親ディレクトリを作る", "UTF-8で書き込む"], "引数": ["root: 作成先のルート", "relative: ルートからの相対パス", "text: 文書の本文"], "戻り値": ["作成したPath"], "副作用": ["ファイルを作る"], "エラー": ["なし"]}
def write(root, relative, text):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


# {"責務": "正常な表は問題にならず、表の数が数えられることを確かめる", "処理": ["段落の後に空行を挟んだ表を検査する", "問題が無いことと表が1つであることを確かめる"], "引数": ["なし"], "戻り値": ["なし"], "副作用": ["なし"], "エラー": ["なし"]}
def test_well_formed_table_is_ok():
    text = "説明の段落。\n\n| 名前 | 説明 |\n| --- | :---: |\n| a | b |\n| c | d |\n"
    assert tables.scan_text(text) == ([], 1)


# {"責務": "本文行の列数がヘッダーと違うと検出することを確かめる", "処理": ["3列のヘッダーに2列の行を置く", "その行の行番号が報告されることを確かめる"], "引数": ["なし"], "戻り値": ["なし"], "副作用": ["なし"], "エラー": ["なし"]}
def test_row_with_wrong_column_count_is_reported():
    text = "| a | b | c |\n| --- | --- | --- |\n| 1 | 2 | 3 |\n| 1 | 2 |\n"
    problems, count = tables.scan_text(text)
    assert count == 1
    assert len(problems) == 1
    lineno, message = problems[0]
    assert lineno == 4 and "期待は 3" in message


# {"責務": "区切り行の列数がヘッダーと違うと検出することを確かめる", "処理": ["2列のヘッダーに3列の区切り行を置く", "区切り行の行番号が報告されることを確かめる"], "引数": ["なし"], "戻り値": ["なし"], "副作用": ["なし"], "エラー": ["なし"]}
def test_delimiter_with_wrong_column_count_is_reported():
    text = "\n| a | b |\n| --- | :---: | ---: |\n| 1 | 2 |\n"
    problems, count = tables.scan_text(text)
    assert count == 1
    assert problems == [(3, "区切り行の列数が見出しと一致しません: 3 (期待は 2)")]


# {"責務": "表の直前が空行でない場合に検出することを確かめる", "処理": ["段落の直後に表を置く", "表の先頭行が報告されることを確かめる"], "引数": ["なし"], "戻り値": ["なし"], "副作用": ["なし"], "エラー": ["なし"]}
def test_table_without_blank_line_before_is_reported():
    text = "説明の段落。\n| a | b |\n| --- | --- |\n| 1 | 2 |\n"
    problems, count = tables.scan_text(text)
    assert count == 1
    assert problems == [(2, "表の直前に空行がありません")]


# {"責務": "文書の先頭の表は直前の空行を求めないことを確かめる", "処理": ["1行目から表で始まる文書を検査する", "問題が無いことを確かめる"], "引数": ["なし"], "戻り値": ["なし"], "副作用": ["なし"], "エラー": ["なし"]}
def test_table_at_document_start_is_ok():
    text = "| a | b |\n| --- | --- |\n| 1 | 2 |\n"
    assert tables.scan_text(text) == ([], 1)


# {"責務": "コードブロック内の縦線を表として扱わないことを確かめる", "処理": ["フェンス内に列数の合わない表の形を置く", "フェンスの外の表だけを数える", "問題と表の数が0であることを確かめる"], "引数": ["なし"], "戻り値": ["なし"], "副作用": ["なし"], "エラー": ["なし"]}
def test_pipes_inside_code_block_are_not_a_table():
    text = (
        "例:\n\n"
        "```text\n"
        "| a | b | c |\n"
        "| --- | --- |\n"
        "| 1 | 2 |\n"
        "```\n\n"
        "~~~\n"
        "| x |\n"
        "| --- | --- |\n"
        "~~~\n"
    )
    assert tables.scan_text(text) == ([], 0)


# {"責務": "エスケープされた縦線をセルの区切りとみなさないことを確かめる", "処理": ["セル内の \\| を含む行を分ける", "列数が正しく数えられることを確かめる"], "引数": ["なし"], "戻り値": ["なし"], "副作用": ["なし"], "エラー": ["なし"]}
def test_escaped_pipe_does_not_split_cell():
    text = "| a | b |\n| --- | --- |\n| x \\| y | z |\n"
    assert tables.scan_text(text) == ([], 1)


# {"責務": "実リポジトリの検査が完了し、出力が規定の形式であることを確かめる", "処理": ["doc/ を対象に main を実行する", "FAIL行の形式と ok 行の形式を確かめる"], "引数": ["capsys: 標準出力の取得"], "戻り値": ["なし"], "副作用": ["標準出力を読む"], "エラー": ["なし"]}
def test_real_repository_check_completes_with_expected_format(capsys):
    code = tables.main(["check_table_style.py", str(ROOT)])
    out = capsys.readouterr().out.splitlines()
    assert code in (0, 1)
    fail_pattern = re.compile(r"^FAIL doc/\S+:\d+ .+$")
    ok_pattern = re.compile(r"^ok files=\d+ tables=\d+$")
    if code == 0:
        assert len(out) == 1 and ok_pattern.match(out[0])
    else:
        assert out and all(fail_pattern.match(line) for line in out)


# {"責務": "main が問題の無い文書で ok 行を出し、0を返すことを確かめる", "処理": ["一時的なルートに正常な表だけの doc/ を作る", "終了コード0と ok 行を確かめる"], "引数": ["tmp_path: 一時ディレクトリ", "capsys: 標準出力の取得"], "戻り値": ["なし"], "副作用": ["一時ディレクトリにファイルを作る"], "エラー": ["なし"]}
def test_main_reports_ok_for_clean_docs(tmp_path, capsys):
    write(tmp_path, "doc/a.md", "段落。\n\n| a | b |\n| --- | --- |\n| 1 | 2 |\n")
    code = tables.main(["check_table_style.py", str(tmp_path)])
    assert code == 0
    assert capsys.readouterr().out.strip() == "ok files=1 tables=1"


# {"責務": "main が違反を FAIL 行で出し、1を返すことを確かめる", "処理": ["列数の合わない表を含む doc/ を作る", "終了コード1と FAIL 行の形式を確かめる"], "引数": ["tmp_path: 一時ディレクトリ", "capsys: 標準出力の取得"], "戻り値": ["なし"], "副作用": ["一時ディレクトリにファイルを作る"], "エラー": ["なし"]}
def test_main_reports_fail_line_for_violation(tmp_path, capsys):
    write(tmp_path, "doc/sub/b.md", "| a | b |\n| --- | --- |\n| 1 |\n")
    code = tables.main(["check_table_style.py", str(tmp_path)])
    assert code == 1
    assert capsys.readouterr().out.strip() == (
        "FAIL doc/sub/b.md:3 行の列数が見出しと一致しません: 1 (期待は 2)"
    )
