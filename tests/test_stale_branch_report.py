import importlib.util
import sys
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools" / "stale_branch_report.py"
spec = importlib.util.spec_from_file_location("stale_branch_report", TOOL)
tool = importlib.util.module_from_spec(spec)
sys.modules["stale_branch_report"] = tool
spec.loader.exec_module(tool)


# {"責務": "keep 指定で残したブランチが削除候補から外れることを確かめる", "処理": ["マージ済みの feat/a を keep に指定する", "接頭辞あり・なしの両方で保持になることを確かめる"], "引数": {}, "戻り値": "なし", "副作用": "なし", "エラー": {}, "補足": []}
def test_keep_is_honored_with_and_without_prefix():
    branches = ["origin/feat/a", "origin/feat/b"]
    merged = {"origin/feat/a", "origin/feat/b"}
    for keep in (["feat/a"], ["origin/feat/a"]):
        result = tool.classify(branches, merged, keep)
        assert "origin/feat/a" in result["keep"]
        assert "origin/feat/a" not in result["delete_candidates"]
        assert result["delete_candidates"] == ["origin/feat/b"]


# {"責務": "origin/HEAD と origin/main が削除候補に入らないことを確かめる", "処理": ["両方をマージ済み集合に入れる", "keep に入れていなくても保持になることを確かめる"], "引数": {}, "戻り値": "なし", "副作用": "なし", "エラー": {}, "補足": []}
def test_head_and_main_are_excluded_even_when_merged():
    branches = ["origin/HEAD", "origin/main", "origin/old"]
    merged = {"origin/HEAD", "origin/main", "origin/old"}
    result = tool.classify(branches, merged, [])
    assert result["keep"] == ["origin/HEAD", "origin/main"]
    assert result["delete_candidates"] == ["origin/old"]
    assert result["unmerged"] == []


# {"責務": "マージされていないブランチが unmerged に一覧されることを確かめる", "処理": ["マージ済み集合に含まれない枝を用意する", "unmerged に入り削除候補に入らないことを確かめる"], "引数": {}, "戻り値": "なし", "副作用": "なし", "エラー": {}, "補足": []}
def test_unmerged_branches_are_listed():
    branches = ["origin/main", "origin/wip", "origin/done"]
    merged = {"origin/main", "origin/done"}
    result = tool.classify(branches, merged, [])
    assert result["unmerged"] == ["origin/wip"]
    assert result["delete_candidates"] == ["origin/done"]


# {"責務": "classify が入力の一覧や集合を変更しないことを確かめる", "処理": ["入力のコピーを作って classify に渡す", "呼び出し後も元の値と同じかを比べる"], "引数": {}, "戻り値": "なし", "副作用": "なし", "エラー": {}, "補足": []}
def test_classify_does_not_mutate_inputs():
    branches = ["origin/main", "origin/old", "origin/wip"]
    merged = {"origin/main", "origin/old"}
    keep = ["wip"]
    before = (list(branches), set(merged), list(keep))
    tool.classify(branches, merged, keep)
    assert (branches, merged, keep) == before


# {"責務": "参照名テキストが空行を除き重複なしで読めることを確かめる", "処理": ["空行と前後空白と重複を含むテキストを渡す", "出現順の一覧になることを確かめる"], "引数": {}, "戻り値": "なし", "副作用": "なし", "エラー": {}, "補足": []}
def test_parse_refs_skips_blank_and_duplicates():
    text = "origin/a\n\n  origin/b  \norigin/a\n"
    assert tool.parse_refs(text) == ["origin/a", "origin/b"]


# {"責務": "--refs-file の内容が read_refs_file で読めることを確かめる", "処理": ["一時ファイルに参照名を書く", "read_refs_file で読み込む"], "引数": {"tmp_path": "pytest の一時ディレクトリ"}, "戻り値": "なし", "副作用": "一時ファイルを作成する", "エラー": {}, "補足": []}
def test_read_refs_file(tmp_path):
    refs = tmp_path / "refs.txt"
    refs.write_text("origin/HEAD\norigin/main\n\norigin/feat/x\n", encoding="utf-8")
    assert tool.read_refs_file(refs) == ["origin/HEAD", "origin/main", "origin/feat/x"]


# {"責務": "format_report が分類の3区分をすべて表示することを確かめる", "処理": ["分類結果を作って表示文字列にする", "3つの見出しと候補名が含まれることを確かめる"], "引数": {}, "戻り値": "なし", "副作用": "なし", "エラー": {}, "補足": []}
def test_format_report_lists_all_sections():
    result = {
        "delete_candidates": ["origin/old"],
        "keep": ["origin/main"],
        "unmerged": ["origin/wip"],
    }
    text = tool.format_report(result)
    assert "削除候補" in text and "origin/old" in text
    assert "保持" in text and "origin/main" in text
    assert "未マージ" in text and "origin/wip" in text
