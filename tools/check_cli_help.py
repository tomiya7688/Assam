"""assam CLI の全サブコマンドに説明(help 文字列)があるかを検査する。

使い方: python tools/check_cli_help.py [リポジトリのルート]
検査は次の1点。
1. assam の argparse 解析器を作り、サブコマンド(入れ子を含む)ごとに help 文字列が空でない。
解析器は subprocess を使わず、parse_args の直前で取り出す。
問題があれば "FAIL <command>" を出して終了コード1。全部あれば "ok commands=N" を出して終了コード0。
"""

import argparse
import sys
from pathlib import Path
from unittest import mock

DEFAULT_ROOT = Path(__file__).resolve().parents[1]


# {"責務": "assam CLI の argparse 解析器を subprocess なしで取り出す", "処理": ["ArgumentParser.parse_args を一時的に差し替える", "main を --help 付きで呼び、解析器を記録して例外で打ち切る", "差し替えを元に戻す"], "引数": ["root: assam を含むリポジトリのルート"], "戻り値": ["assam.cli が構築した argparse.ArgumentParser"], "副作用": ["sys.path にルートを追加する"], "エラー": ["解析器が取り出せない場合は RuntimeError を送出する"]}
def load_cli_parser(root=DEFAULT_ROOT):
    root_text = str(Path(root))
    if root_text not in sys.path:
        sys.path.insert(0, root_text)
    from assam import cli

    captured = {}

    class _Captured(Exception):
        pass

    def _capture(self, args=None, namespace=None):
        captured["parser"] = self
        raise _Captured()

    with mock.patch.object(argparse.ArgumentParser, "parse_args", _capture):
        try:
            cli.main(["--help"])
        except _Captured:
            pass
    if "parser" not in captured:
        raise RuntimeError("assam CLI の解析器を取り出せませんでした")
    return captured["parser"]


# {"責務": "解析器のサブコマンド(入れ子を含む)を名前と help 文字列の組で列挙する", "処理": ["_subparsers の選択肢を再帰的にたどる", "各サブコマンドの help 文字列を取り出す(無ければ空文字)"], "引数": ["parser: argparse.ArgumentParser", "prefix: 親コマンドの名前(空文字で最上位)"], "戻り値": ["(コマンド名, help文字列) の一覧"], "副作用": ["なし"], "エラー": ["なし"]}
def iter_commands(parser, prefix=""):
    commands = []
    for action in parser._actions:
        if not isinstance(action, argparse._SubParsersAction):
            continue
        helps = {choice.dest: choice.help or "" for choice in action._choices_actions}
        for name, subparser in action.choices.items():
            full = f"{prefix} {name}".strip()
            commands.append((full, helps.get(name, "")))
            commands.extend(iter_commands(subparser, full))
    return commands


# {"責務": "help 文字列が空のサブコマンドを見つける", "処理": ["iter_commands で全サブコマンドを列挙する", "help が空白だけのものを空として集める"], "引数": ["parser: argparse.ArgumentParser"], "戻り値": ["(コマンド名, help文字列) のうち空のものの一覧"], "副作用": ["なし"], "エラー": ["なし"]}
def find_missing_help(parser):
    return [(name, text) for name, text in iter_commands(parser) if not text.strip()]


# {"責務": "CLI の help の一貫性を検査し、結果を標準出力に出す", "処理": ["リポジトリのルートを決める", "解析器を取り出して全サブコマンドを数える", "help が空のものを FAIL として出す", "問題の有無で終了コードを決める"], "引数": ["argv: 引数の一覧(省略時は sys.argv)"], "戻り値": ["終了コード(問題なし0、問題あり1)"], "副作用": ["標準出力への表示"], "エラー": ["解析器が取り出せない場合は RuntimeError を送出する"]}
def main(argv=None):
    argv = sys.argv if argv is None else argv
    root = Path(argv[1]) if argv is not None and len(argv) > 1 else DEFAULT_ROOT
    parser = load_cli_parser(root)
    commands = iter_commands(parser)
    missing = find_missing_help(parser)
    for name, _ in missing:
        print(f"FAIL {name}")
    if missing:
        return 1
    print(f"ok commands={len(commands)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
