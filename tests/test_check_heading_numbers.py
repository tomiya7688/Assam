"""見出し番号の連続性検査(tools/check_heading_numbers.py)の回帰テスト。"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import check_heading_numbers as headings  # noqa: E402


# {"責務": "テスト用に文書ファイルを作る", "処理": ["必要な親ディレクトリを作る", "UTF-8で書き込む"], "引数": ["root: 作成先のルート", "relative: ルートからの相対パス", "text: 文書の本文"], "戻り値": ["作成したPath"], "副作用": ["ファイルを作る"], "エラー": ["なし"]}
def write(root, relative, text):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


# {"責務": "連続した番号の見出しは問題にならないことを確かめる", "処理": ["1,2,3と続く文書を検査する", "問題が無いことを確かめる"], "引数": ["なし"], "戻り値": ["なし"], "副作用": ["なし"], "エラー": ["なし"]}
def test_consecutive_numbers_are_ok():
    text = "# 題\n\n## 1. 概要\n\n## 2. 方針\n\n## 3. 検査\n"
    assert headings.check_text(text) == []


# {"責務": "飛び番(gap)を検出することを確かめる", "処理": ["1,2,4と続く文書を検査する", "期待値3の不連続として報告されることを確かめる"], "引数": ["なし"], "戻り値": ["なし"], "副作用": ["なし"], "エラー": ["なし"]}
def test_gap_is_reported():
    text = "## 1. 概要\n\n## 2. 方針\n\n## 4. 検査\n"
    problems = headings.check_text(text)
    assert len(problems) == 1
    lineno, message = problems[0]
    assert lineno == 5 and "4" in message and "期待は 3" in message


# {"責務": "重複(repeat)を検出することを確かめる", "処理": ["2が2回続く文書を検査する", "2つ目の行が報告されることを確かめる"], "引数": ["なし"], "戻り値": ["なし"], "副作用": ["なし"], "エラー": ["なし"]}
def test_repeat_is_reported():
    text = "## 1. 概要\n\n## 2. 方針\n\n## 2. 検査\n"
    problems = headings.check_text(text)
    assert len(problems) == 1
    assert problems[0][0] == 5 and "期待は 3" in problems[0][1]


# {"責務": "コードブロック内の番号付き行を見出しとして扱わないことを確かめる", "処理": ["フェンス内に飛び番の#行を置く", "フェンスの外の連続した見出しだけを検査する", "問題が無いことを確かめる"], "引数": ["なし"], "戻り値": ["なし"], "副作用": ["なし"], "エラー": ["なし"]}
def test_code_block_headings_are_ignored():
    text = (
        "## 1. 概要\n\n"
        "```markdown\n"
        "## 9. 例\n"
        "## 9. 例\n"
        "```\n\n"
        "~~~\n"
        "## 7. 例\n"
        "~~~\n\n"
        "## 2. 方針\n"
    )
    assert headings.check_text(text) == []


# {"責務": "下位階層の番号が親の見出しごとに1から数え直されることを確かめる", "処理": ["## 2. の下に ### 1. を置く", "次の ## 3. で ### は1から始まる文書を検査する"], "引数": ["なし"], "戻り値": ["なし"], "副作用": ["なし"], "エラー": ["なし"]}
def test_lower_level_restarts_under_each_parent():
    text = (
        "## 1. 概要\n\n"
        "### 1. 目的\n\n"
        "### 2. 範囲\n\n"
        "## 2. 方針\n\n"
        "### 1. 手順\n\n"
        "## 3. 検査\n"
    )
    assert headings.check_text(text) == []


# {"責務": "0から始まる番号(要約)を許し、その後の連続性は保たれることを確かめる", "処理": ["## 0. から始まり 1,2 と続く文書を検査する", "2の後に重複があれば検出する"], "引数": ["なし"], "戻り値": ["なし"], "副作用": ["なし"], "エラー": ["なし"]}
def test_zero_start_is_allowed():
    assert headings.check_text("## 0. 要約\n\n## 1. 問題\n\n## 2. 目標\n") == []
    problems = headings.check_text("## 0. 要約\n\n## 1. 問題\n\n## 1. 目標\n")
    assert len(problems) == 1 and problems[0][0] == 5


# {"責務": "番号の無い見出しは連続性を壊さないことを確かめる", "処理": ["1,無番号,2と続く文書を検査する", "問題が無いことを確かめる"], "引数": ["なし"], "戻り値": ["なし"], "副作用": ["なし"], "エラー": ["なし"]}
def test_unnumbered_heading_does_not_break_sequence():
    text = "## 1. 概要\n\n## 付録\n\n## 2. 方針\n"
    assert headings.check_text(text) == []


# {"責務": "main が問題の無い文書で0を返し、問題のある文書で1を返すことを確かめる", "処理": ["正しい文書だけを置いて0を確かめる", "飛び番の文書を足して1を確かめ、FAIL行の形式も確かめる"], "引数": ["tmp_path: 一時ディレクトリ", "capsys: 標準出力の捕捉"], "戻り値": ["なし"], "副作用": ["一時ディレクトリにファイルを作る"], "エラー": ["なし"]}
def test_main_reports_fail_and_exit_code(tmp_path, capsys):
    write(tmp_path, "doc/jp/a.md", "## 1. 概要\n\n## 2. 方針\n")
    write(tmp_path, "doc/jp/設計/b.md", "## 1. 概要\n\n## 2. 方針\n")
    assert headings.main(["check_heading_numbers.py", str(tmp_path)]) == 0
    assert capsys.readouterr().out.strip() == "ok 2 files"

    write(tmp_path, "doc/jp/設計/c.md", "## 1. 概要\n\n## 3. 方針\n")
    assert headings.main(["check_heading_numbers.py", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert out.startswith("FAIL doc/jp/設計/c.md:3 ")
