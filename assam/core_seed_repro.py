"""Core v1の乱数プログラムについて、同じseedで作り直した結果が同じかを報告する。

同じseedで乱数プログラムを2回作り、テキストと、CoreVMで実行したstatusが一致するかを見る。
開発者コマンド（`assam core seed-repro`）が使う。
"""

from __future__ import annotations

from . import core_random
from .core_parser import CoreParser
from .core_vm import CoreVM


# {"責務": "1つのCoreテキストをCoreVMで実行し、statusを返す", "処理": ["テキストを解析する", "CoreVMで最後まで実行する", "観測のstatusを返す"], "引数": ["text: Coreのテキスト"], "戻り値": ["status文字列(halted/trapped/limit)"], "副作用": [], "エラー": ["構文違反はCoreSyntaxError、VMの検査違反はValueError"]}
def _status(text: str) -> str:
    return CoreVM(CoreParser().parse(text)).run()["status"]


# {"責務": "同じseedで乱数プログラムを2回作り、テキストと実行statusが同じかを報告する", "処理": ["random_programを同じseedで2回呼ぶ", "2つのテキストを比べる", "それぞれをCoreVMで実行しstatusを比べる"], "引数": ["seed: 乱数の種", "length: 命令数"], "戻り値": ["{seed, same_text, same_status}のdict"], "副作用": [], "エラー": ["生成したテキストが構文違反ならCoreSyntaxError、VMの検査違反ならValueError"]}
def seed_repro(seed: int, length: int = 40) -> dict:
    first = core_random.random_program(seed, length)
    second = core_random.random_program(seed, length)
    return {
        "seed": seed,
        "same_text": first == second,
        "same_status": _status(first) == _status(second),
    }
