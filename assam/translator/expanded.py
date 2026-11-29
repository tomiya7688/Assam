"""記号的に展開された1つのターゲット命令を表す。"""

from __future__ import annotations

from dataclasses import dataclass


# {"責務": "展開後の1命令(ターゲット命令名と解決済みoperand)を保持する", "フィールド": ["opcode: ターゲット命令名", "operands: 解決済みoperandの列(ターゲット名・整数・label名・helper参照)", "source_index: 元のCore命令のindex"], "副作用": [], "エラー": [], "補足": "機械語への符号化はencoder境界の責務で、ここでは扱わない"}
@dataclass(frozen=True)
class ExpandedInstruction:
    opcode: str
    operands: tuple
    source_index: int
