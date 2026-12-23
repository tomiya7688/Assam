"""Core v1 textのプログラムの複雑度（命令数・分岐命令数・jump命令数）を数える。

純粋な関数で、入力はテキストだけを扱う。CLIは `assam core complexity` が complexity_report を呼ぶ。
分岐は core_tools.CATEGORIES["branch"] の命令、jumpは core_names.FULL_NAMES で名前が jump_ で始まる命令とする。Core v1には jmp という命令がないので、jumpは jal と jr になる（分岐にも入る）。
"""

from __future__ import annotations

from .core_names import FULL_NAMES
from .core_tools import CATEGORIES, parse


# {"責務": "Core v1 textの命令数・分岐命令数・jump命令数を数える", "処理": ["テキストを解析する", "命令数を数える", "分岐の種類（CATEGORIES[\"branch\"]）に入る命令を数える", "full名がjump_で始まる命令を数える"], "引数": ["program_text: Core v1のテキスト（strまたはUTF-8のbytes）"], "戻り値": ["{instructions, branches, jumps}のdict"], "副作用": [], "エラー": ["構文違反はCoreSyntaxError"]}
def complexity_report(program_text) -> dict:
    program = parse(program_text)
    branch_names = CATEGORIES["branch"]
    jump_names = {name for name, full in FULL_NAMES.items() if full.startswith("jump_")}
    opcodes = [instruction.opcode for instruction in program.instructions]
    return {
        "instructions": len(opcodes),
        "branches": sum(1 for opcode in opcodes if opcode in branch_names),
        "jumps": sum(1 for opcode in opcodes if opcode in jump_names),
    }
