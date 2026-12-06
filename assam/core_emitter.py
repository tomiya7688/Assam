"""Core v1のProgramをcanonical textにする。"""

from __future__ import annotations

from .core_names import FULL_NAMES, SPELLINGS
from .core_parser import CoreParser
from .instruction_set import InstructionSet
from .ir import Program


# {"責務": "Program(IR)をCore v1 canonical textにする", "フィールド": ["_parser: 出力を検証するCoreParser"]}
class CoreEmitter:
    # {"責務": "検証用のparserと出力する表記を用意する", "処理": ["表記を検査する", "fullなら正規名→フルネームの表を作る", "表記に合うparserを作る"], "引数": ["spelling: short(正規名)またはfull(フルネーム)"], "戻り値": [], "副作用": [], "エラー": ["未知の表記はValueError"]}
    def __init__(self, spelling: str = "short") -> None:
        if spelling not in SPELLINGS:
            raise ValueError(f"spelling must be one of {SPELLINGS}")
        self._names = dict(FULL_NAMES) if spelling == "full" else {}
        self._parser = CoreParser(spelling=spelling)

    # {"責務": "ProgramをCore v1 canonical textにする", "処理": ["印とlabel位置を検査する", "labelと命令を正規形で並べる", "出力を解析し直し元のProgramと一致することを確かめる"], "引数": ["program: v1印か印なしのProgram"], "戻り値": ["canonical text(命令がなければ空文字列)"], "副作用": [], "エラー": ["Core v1として不正ならCoreSyntaxError(位置は出力text上)", "別profileの印・範囲外label・textで表せない内容はValueError"]}
    def emit(self, program: Program) -> str:
        if program.profile not in (None, InstructionSet.core_v1_profile_marker()):
            raise ValueError(f"not a Core v1 program: {program.profile!r}")
        count = len(program.instructions)
        names: list[list[str]] = [[] for _ in range(count)]
        for name, index in program.labels.items():
            if type(index) is not int or not 0 <= index < count:
                raise ValueError(
                    f"label {name!r} points outside the program: {index!r}"
                )
            names[index].append(name)
        lines = []
        for labels, instruction in zip(names, program.instructions):
            lines.extend(f"{name}:" for name in labels)
            operands = ", ".join(str(operand) for operand in instruction.operands)
            name = self._names.get(instruction.opcode, instruction.opcode)
            lines.append(f"    {name} {operands}".rstrip(" "))
        text = "".join(f"{line}\n" for line in lines)
        # opcodeやlabel名に紛れた改行・コメントで別の内容にならないことを往復で保証する
        parsed = self._parser.parse(text)
        if parsed.labels != program.labels or [  # 表記の違いは正規名で比べる
            i.to_dict() for i in parsed.instructions
        ] != [i.to_dict() for i in program.instructions]:
            raise ValueError("program cannot be represented as Core v1 canonical text")
        return text
