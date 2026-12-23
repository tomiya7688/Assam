"""Core IR(Program)をCore v1 canonical textに戻す(disassemble)。assemble(テキストからIR)の逆。

IRは schema v2 の JSON オブジェクト(Program.to_dict の形)として受け取る。正規形の書き方は CoreEmitter に任せ、
出力は assemble で読み戻すと同じIRになることを CoreEmitter が往復で確かめる。
"""

from __future__ import annotations

import json

from .core_emitter import CoreEmitter
from .ir import Program


# {"責務": "IR(Program、JSONのobject、またはそのJSON文字列)をCore v1 canonical textにする", "処理": ["JSON文字列やobjectならProgramにする", "CoreEmitterで正規形にする(往復検査を含む)"], "引数": ["ir: Program、IRのdict、またはIRのJSON文字列(str/bytes)", "spelling: 出力の表記(short または full)"], "戻り値": ["Core v1 canonical text(命令がなければ空文字列)"], "副作用": [], "エラー": ["JSONの形が不正・IRとして不正ならValueError", "Core v1で表せない内容(文字列リテラル等)はValueError"]}
def disassemble(ir, spelling: str = "short") -> str:
    if isinstance(ir, (str, bytes)):
        ir = json.loads(ir)
    if not isinstance(ir, Program):
        if not isinstance(ir, dict):
            raise ValueError("IR must be a JSON object")
        ir = Program.from_dict(ir)
    return CoreEmitter(spelling=spelling).emit(ir)
