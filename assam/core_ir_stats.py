"""Core v1のIR（JSON）の命令数とlabel数を数える。

純粋な関数で、入力はIRのProgramまたはIR JSONに対応するdictを扱う。CLIは `assam core ir-stats` が ir_stats を呼ぶ。
命令数は Program.instructions の件数、label数は Program.labels（label名から命令indexへの表）の件数とする。既存のIR読込（ir.Program.from_dict と from_json）の形をそのまま使い、推測で数えない。
"""

from __future__ import annotations

from .ir import Program


# {"責務": "IRの命令数とlabel数を数える", "処理": ["引数がProgramでなければdictとしてProgram.from_dictで読む", "instructionsの件数を数える", "labelsの件数を数える"], "引数": ["ir: ir.Program、またはIR JSONに対応するdict"], "戻り値": ["{instructions: int, labels: int}のdict"], "副作用": [], "エラー": ["IRの形が不正なときはValueError（ir.Program.from_dictと同じ）"]}
def ir_stats(ir) -> dict:
    program = ir if isinstance(ir, Program) else Program.from_dict(ir)
    return {
        "instructions": len(program.instructions),
        "labels": len(program.labels),
    }
