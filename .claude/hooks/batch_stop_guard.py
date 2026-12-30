"""Stop フック: 並列バッチの台帳が 8〜12 件の規則を満たさない時、補充するまで終わらせない。

処理:
  1) 標準入力の JSON を読む。読めなければ stop_hook_active は false とみなす
  2) stop_hook_active が true なら無条件で 0 を返す(無限ループ防止)
  3) 台帳 (.claude/batch/ledger.json) が無ければ 0 を返す(他の作業を止めないため)
  4) tools/batch_ledger.py の check_ledger で調べ、違反があれば標準エラーに理由を出して 2 を返す
プロジェクトルートは環境変数 CLAUDE_PROJECT_DIR を優先し、無ければこのファイルの 2 階層上。
"""

import importlib.util
import json
import os
import sys
from pathlib import Path

HOOK_ROOT = Path(__file__).resolve().parents[2]
LEDGER_REL = Path(".claude") / "batch" / "ledger.json"
TOOL_REL = Path("tools") / "batch_ledger.py"


# {
#   "責務": "プロジェクトのルートフォルダを決める",
#   "処理": ["環境変数 CLAUDE_PROJECT_DIR があればそれを使う", "無ければこのファイルの 2 階層上を使う"],
#   "引数": "なし",
#   "戻り値": {"root": "プロジェクトルートのパス"}
# }
def project_root():
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or HOOK_ROOT)


# {
#   "責務": "標準入力の JSON から stop_hook_active を読む",
#   "処理": ["標準入力を JSON として読む", "読めない、または辞書でなければ false とみなす"],
#   "引数": "なし（標準入力を読む）",
#   "戻り値": {"active": "stop_hook_active が true なら True"}
# }
def stop_hook_active():
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return False
    return isinstance(payload, dict) and payload.get("stop_hook_active") is True


# {
#   "責務": "プロジェクト内の tools/batch_ledger.py を読み込む",
#   "処理": ["ファイルが無ければ None を返す", "あればモジュールとして読み込んで返す"],
#   "引数": {"root": "プロジェクトルートのパス"},
#   "戻り値": {"module": "読み込んだモジュール、または None"}
# }
def load_checker(root):
    tool = root / TOOL_REL
    if not tool.is_file():
        return None
    spec = importlib.util.spec_from_file_location("batch_ledger_tool", tool)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# {
#   "責務": "停止時の判定を行い、終了コードを返す",
#   "処理": [
#     "stop_hook_active が true なら 0",
#     "台帳か検査ツールが無ければ 0",
#     "違反があれば理由を標準エラーに出して 2、無ければ 0"
#   ],
#   "引数": "なし",
#   "戻り値": {"code": "終了コード（0 は通す、2 は補充を促して止める）"}
# }
def main():
    if stop_hook_active():
        return 0
    root = project_root()
    ledger = root / LEDGER_REL
    if not ledger.is_file():
        return 0
    checker = load_checker(root)
    if checker is None:
        return 0
    problems = checker.check_ledger(ledger)
    if not problems:
        return 0
    sys.stderr.write(
        "並列バッチを 8〜12 件に補充してから終えること。不足: "
        + "; ".join(problems)
        + "\n"
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
