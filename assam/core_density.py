"""conformanceケースごとの命令密度（命令あたりの領域・バイト）を報告する。

命令数は core_complexity.complexity_report、領域は core_memory.estimate_memory の memory_bytes を使う。
Core v1のテキストだけを対象にし、profileがfullのケースと、構文違反を期待する（expect.accepted=false）ケースは外す。
CLIの `assam core density` が density_report を呼ぶ。
"""

from __future__ import annotations

from pathlib import Path

from .conformance_tools import load_dir
from .core_complexity import complexity_report
from .core_memory import estimate_memory


# {"責務": "1つのケースの命令数・領域・命令あたりの領域を求める", "処理": ["ソースのテキストから命令数を数える", "estimate_memoryのmemory_bytesを領域とする", "命令数が0ならbytes_per_instructionをNoneにする", "それ以外は領域を命令数で割って小数第2位に丸める"], "引数": ["case: ConformanceCase（profileがcoreのケース）"], "戻り値": ["{case: ケースid, instructions: 命令数, memory_bytes: 領域（バイト）, bytes_per_instruction: 命令あたりのバイト数（命令0ならNone）}"], "副作用": [], "エラー": ["ソースの構文違反はCoreSyntaxErrorをそのまま送出する"]}
def _density_row(case) -> dict:
    text = case.data["source"]["text"]
    instructions = complexity_report(text)["instructions"]
    memory_bytes = estimate_memory(text)["memory_bytes"]
    per_instruction = None
    if instructions > 0:
        per_instruction = round(memory_bytes / instructions, 2)
    return {
        "case": case.id,
        "instructions": instructions,
        "memory_bytes": memory_bytes,
        "bytes_per_instruction": per_instruction,
    }


# {"責務": "ディレクトリのCore v1ケースそれぞれについて命令密度を報告する", "処理": ["ケースをすべて読む（ファイル名順）", "profileがcoreで、構文違反を期待しない（expect.acceptedがFalseでない）ケースだけを対象にする", "ケースごとに命令数・領域・命令あたりの領域を求める"], "引数": ["directory: ケースのディレクトリ（strまたはPath）"], "戻り値": ["ケースごとの{case, instructions, memory_bytes, bytes_per_instruction}の一覧"], "副作用": ["ケースのファイルを読む"], "エラー": ["不正なケースはValueError、対象ケースの構文違反はCoreSyntaxError"]}
def density_report(directory) -> list[dict]:
    cases = load_dir(Path(directory))
    return [
        _density_row(case)
        for case in cases
        if case.data.get("profile", {}).get("name") == "core"
        and case.data.get("expect", {}).get("accepted") is not False
    ]
