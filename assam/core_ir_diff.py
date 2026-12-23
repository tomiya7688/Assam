"""2つのCore IR（Program）の差分を、正規形テキストの行単位unified diffで返す。

IRを CoreEmitter で正規形のtextにしてから、core_tools.diff と同じ difflib の unified diff を使う。
新しい比較の仕組みは作らない。CLIは assam/cli.py の `core ir-diff` がこれを呼ぶ。
"""

from __future__ import annotations

import difflib

from .core_emitter import CoreEmitter
from .ir import Program


# {"責務": "2つのCore IRの正規形テキストの差分をunified diffで返す", "処理": ["両方をCoreEmitterで正規形のtextにする", "行単位のunified diffを作る"], "引数": ["a_ir: 比較前のProgram(Core v1)", "b_ir: 比較後のProgram(Core v1)"], "戻り値": ["差分テキスト（同じなら空文字列）"], "副作用": [], "エラー": ["Core v1として不正・別profileならValueError、CoreSyntaxError（emitの仕様に従う）"]}
def ir_diff(a_ir: Program, b_ir: Program) -> str:
    emitter = CoreEmitter()
    before = emitter.emit(a_ir).splitlines(keepends=True)
    after = emitter.emit(b_ir).splitlines(keepends=True)
    return "".join(
        difflib.unified_diff(before, after, fromfile="before", tofile="after")
    )
