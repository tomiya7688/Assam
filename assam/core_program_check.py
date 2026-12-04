"""Core v1のProgram(IR)を実行前に検査する(load時の静的検証)。"""

from __future__ import annotations

from .instruction_set import InstructionSet
from .ir import Immediate, Program, Register, StringLiteral, Symbol

REGISTER_COUNT = 32
_RANGES = {
    "immediate": (-(2**63), 2**64 - 1),
    "memory_offset": (-(2**31), 2**31 - 1),
    "trap_code": (0, 2**32 - 1),
    "helper_id": (0, 2**32 - 1),
}


# {"責務": "Core v1 ProgramがCore規則を満たすか実行前に検査する", "処理": ["profile印・opcode・operand数と種別・範囲を検査", "label参照と命令位置を検査", "違反を全件集めてValueErrorにする"], "フィールド": ["definitions: Core v1命令定義(mnemonicから項目)"], "副作用": [], "エラー": ["違反があればValueError(診断コード付きの全件)"]}
class CoreProgramValidator:
    # {"責務": "検査器を初期化する", "処理": ["Core v1定義を取得"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def __init__(self) -> None:
        self._definitions = InstructionSet().core_v1_definitions()

    # {"責務": "Programを検査する", "処理": ["profile印を確認", "命令ごとに検査", "label表を検査", "違反があれば全件まとめて例外"], "引数": ["program: 検査するProgram"], "戻り値": [], "副作用": [], "エラー": ["違反があればValueError"]}
    def check(self, program: Program) -> None:
        problems: list[str] = []
        if (
            program.profile is not None
            and program.profile != InstructionSet.core_v1_profile_marker()
        ):
            problems.append(
                "core.profile.disallowed: program is not marked as Assam Core v1"
            )
        count = len(program.instructions)
        for name, index in program.labels.items():
            if not 0 <= index < count:
                problems.append(
                    f"core.syntax.label_dangling: label {name!r} points outside the program"
                )
        for index, instruction in enumerate(program.instructions):
            definition = self._definitions.get(instruction.opcode)
            if definition is None:
                problems.append(
                    f"core.syntax.unknown_opcode: instruction {index} ({instruction.opcode!r})"
                )
                continue
            kinds = [operand["kind"] for operand in definition["operands"]]
            if len(kinds) != len(instruction.operands):
                problems.append(
                    f"core.syntax.operand_count: instruction {index} ({instruction.opcode}) "
                    f"expects {len(kinds)} operands"
                )
                continue
            for position, (kind, operand) in enumerate(
                zip(kinds, instruction.operands), 1
            ):
                message = self._operand_problem(kind, operand, program)
                if message is not None:
                    problems.append(
                        f"{message}: instruction {index} ({instruction.opcode}) operand {position}"
                    )
        if problems:
            raise ValueError("; ".join(problems))

    # {"責務": "1つのoperandが期待種別を満たすか判定する", "処理": ["文字列は禁止", "registerは範囲を検査", "symbolはlabel存在を検査", "即値系は種別ごとの範囲を検査"], "引数": ["kind: registryの種別", "operand: 型付きoperand", "program: label表を含むProgram"], "戻り値": ["問題があれば診断文字列、なければNone"], "副作用": [], "エラー": []}
    @staticmethod
    def _operand_problem(kind: str, operand, program: Program) -> str | None:
        if isinstance(operand, StringLiteral):
            return "core.profile.disallowed: string operand"
        if kind == "register":
            if not isinstance(operand, Register):
                return "core.syntax.operand_kind: expected a register"
            if operand.index >= REGISTER_COUNT:
                return f"core.syntax.register_range: {operand.name}"
            return None
        if kind == "symbol":
            if not isinstance(operand, Symbol):
                return "core.syntax.operand_kind: expected a label"
            if operand.name not in program.labels:
                return f"core.syntax.label_undefined: {operand.name!r}"
            return None
        if kind not in _RANGES:
            return f"core.syntax.operand_kind: unsupported kind {kind!r}"
        if not isinstance(operand, Immediate):
            return "core.syntax.operand_kind: expected an immediate"
        low, high = _RANGES[kind]
        if not low <= operand.value <= high:
            return (
                f"core.syntax.immediate_range: {operand.value} outside [{low}, {high}]"
            )
        return None
