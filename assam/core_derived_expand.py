"""1つの派生命令名を、基底のCore命令の列(テキストの行)へ展開する(機能候補74)。

展開規則は assam/derived.py の lower_instruction を使う。ここでは名前だけを受け取り、
派生の種別表(derived_operand_kinds)から見本のオペランドを作って展開するだけで、新しい規則は持たない。
"""

from __future__ import annotations

from .derived import derived_operand_kinds, lower_instruction
from .ir import Instruction, Register, Symbol

# 見本のオペランド: 宛先・左・右の順に r1, r2, r3 を使い、分岐の飛び先は target とする
_SAMPLE_REGISTERS = (1, 2, 3)
_SAMPLE_LABEL = "target"


# {"責務": "派生名の種別に合わせた見本のオペランドを作る", "処理": ["種別ごとに見本を並べる", "registerはr1からr3、symbolはtargetにする"], "引数": ["kinds: オペランド種別の列"], "戻り値": ["見本オペランドの列"], "副作用": [], "エラー": ["未知の種別はValueError"]}
def _sample_operands(kinds: list[str]) -> tuple:
    registers = iter(_SAMPLE_REGISTERS)
    operands = []
    for kind in kinds:
        if kind == "register":
            operands.append(Register(next(registers)))
        elif kind == "symbol":
            operands.append(Symbol(_SAMPLE_LABEL))
        else:
            raise ValueError(f"unknown operand kind: {kind!r}")
    return tuple(operands)


# {"責務": "1つの派生命令名を基底の命令の列(テキストの行)にする", "処理": ["派生名の表で名前を確かめる", "見本のオペランドで派生命令を作る", "既存のlower_instructionで基底の列にし、1行1命令の文字列にする"], "引数": ["name: 派生命令の名前(sub, or, not など)"], "戻り値": ["基底命令だけの行のリスト(例: ['const r24, -1', 'mul r25, r3, r24', 'add r1, r2, r25'])"], "副作用": [], "エラー": ["未知の派生名はValueError"]}
def expand_derived(name: str) -> list[str]:
    kinds = derived_operand_kinds()
    if name not in kinds:
        raise ValueError(f"unknown derived name: {name!r}")
    instruction = Instruction(name, _sample_operands(kinds[name]))
    lines = []
    for item in lower_instruction(instruction):
        operands = ", ".join(str(operand) for operand in item.operands)
        lines.append(f"{item.opcode} {operands}".rstrip(" "))
    return lines
