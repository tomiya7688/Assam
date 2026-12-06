"""Assam(アセンブラ)の入口: 派生命令を含むテキストを、基底のCore Programへ展開する(PRO-28)。"""

from __future__ import annotations

from .core_parser import CoreParser
from .derived import lower_program
from .ir import Program


# {"責務": "派生命令を含むアセンブラのテキストを、基底のCore v1 Programにする", "処理": ["派生の名前を受け付けて読む", "派生を基底の列へ展開しラベルを付け替える"], "引数": ["text: アセンブラのテキスト"], "戻り値": ["基底命令だけのCore v1 Program"], "副作用": [], "エラー": ["読込み・一時不足でCoreParseErrorまたはValueError"]}
def assemble(text: str) -> Program:
    return lower_program(CoreParser(derived=True).parse(text))
