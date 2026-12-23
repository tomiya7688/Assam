"""assam CLI の help 一貫性検査(tools/check_cli_help.py)の回帰テスト。"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import check_cli_help as cli_help  # noqa: E402


# {"責務": "help 無しのサブコマンドと help 有りのサブコマンドを持つダミー解析器を作る", "処理": ["最上位にサブコマンドを2つ登録する", "片方だけ help を付ける"], "引数": ["なし"], "戻り値": ["argparse.ArgumentParser"], "副作用": ["なし"], "エラー": ["なし"]}
def make_dummy_parser():
    parser = argparse.ArgumentParser(prog="dummy")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("documented", help="説明がある")
    sub.add_parser("undocumented")
    return parser


# {"責務": "assam CLI の全サブコマンドに help 文字列があることを確かめる", "処理": ["検査ツールを main で実行する", "終了コード0と ok の表示を確かめる"], "引数": ["capsys: 標準出力の取得"], "戻り値": ["なし"], "副作用": ["なし"], "エラー": ["なし"]}
def test_all_cli_commands_have_help(capsys):
    assert cli_help.main(["check_cli_help.py", str(ROOT)]) == 0
    out = capsys.readouterr().out
    assert out.startswith("ok commands=")
    assert int(out.split("=")[1]) > 0


# {"責務": "help 無しのダミー解析器が FAIL として検出されることを確かめる", "処理": ["空の help を持つコマンドを列挙する", "undocumented だけが見つかることを確かめる"], "引数": ["なし"], "戻り値": ["なし"], "副作用": ["なし"], "エラー": ["なし"]}
def test_dummy_parser_without_help_is_reported():
    missing = cli_help.find_missing_help(make_dummy_parser())
    assert missing == [("undocumented", "")]


# {"責務": "問題のある解析器で検査が終了コード1と FAIL 行を返すことを確かめる", "処理": ["ダミー解析器を検査関数に渡す", "FAIL 行と終了コード1の組を確かめる"], "引数": ["capsys: 標準出力の取得", "monkeypatch: 解析器の差し替え"], "戻り値": ["なし"], "副作用": ["なし"], "エラー": ["なし"]}
def test_main_fails_with_dummy_parser(capsys, monkeypatch):
    monkeypatch.setattr(cli_help, "load_cli_parser", lambda root: make_dummy_parser())
    assert cli_help.main(["check_cli_help.py", str(ROOT)]) == 1
    assert capsys.readouterr().out == "FAIL undocumented\n"
