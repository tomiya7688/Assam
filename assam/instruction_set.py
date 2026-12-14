"""Load the versioned canonical Assam instruction registry."""

from __future__ import annotations


from .instruction_registry import load_registry
from .ir import Immediate, Program, Register, StringLiteral, Symbol
from .profile import DRAFT_REMOVED_MESSAGE, ProgramProfile

DEFAULT_REGISTER_COUNT = 32  # r0..r31 in both Full and Core (WP-B1)


# {"責務": "Fullの命令定義とCore v1の命令定義を提供し、Programを検査する", "フィールド": ["register_count: 使えるレジスタ数"], "副作用": [], "エラー": ["不正な指定はValueError"]}
class InstructionSet:
    """Single source for instruction syntax, execution metadata, and effects."""

    # Fullの定義(VM・analyzer・parserが使う)とCore v1の定義を別々に持つ
    _definitions, _names, _core_v1, _registry = load_registry()

    def __init__(self, register_count: int = DEFAULT_REGISTER_COUNT) -> None:
        if type(register_count) is not int or register_count < 1:
            raise ValueError("register_count must be positive")
        self.register_count = register_count

    def canonical_opcode(self, opcode: str) -> str | None:
        return self._names.get(opcode.lower())

    def definition(self, opcode: str) -> dict | None:
        canonical = self.canonical_opcode(opcode)
        return self._definitions.get(canonical) if canonical is not None else None

    def definitions(self) -> dict[str, dict]:
        return {
            name: definition.copy() for name, definition in self._definitions.items()
        }

    # {"責務": "Core v1命令の定義表を返す", "処理": ["各定義をコピーして返す"], "引数": [], "戻り値": ["mnemonicから定義への辞書"], "副作用": [], "エラー": []}
    def core_v1_definitions(self) -> dict[str, dict]:
        """Core v1命令の定義(mnemonic→項目)。parserが使い、VMはB4で使う。"""
        return {name: definition.copy() for name, definition in self._core_v1.items()}

    @classmethod
    def registry_metadata(cls) -> dict:
        return cls._registry.copy()

    @classmethod
    # {"責務": "Core v1のprofile印を返す", "処理": ["固定値を返す"], "引数": [], "戻り値": ["ProgramProfile(Assam Core, 1, 3)"], "副作用": [], "エラー": []}
    def core_v1_profile_marker(cls) -> ProgramProfile:
        return ProgramProfile("Assam Core", "1", 3)

    # {"責務": "Programのprofileを決める(要求と印の整合を検査する)", "処理": ["v1の印はcore-v1を明示した解析だけが受ける", "廃止したDraftの印と要求coreは移行案内つきで拒否する", "要求profileの値を検査する"], "引数": ["program: 検査するProgram", "requested: 要求するprofile(省略可)"], "戻り値": ["決まったprofile名(fullかcore-v1)"], "副作用": [], "エラー": ["未知のprofile、未知の印、Draftの指定、要求と印の不一致はValueError"]}
    def resolve_profile(self, program: Program, requested: str | None = None) -> str:
        marker = program.profile
        if marker is not None:
            if marker == self.core_v1_profile_marker():
                # v1の印はcore-v1を明示した解析だけが受ける。Full VM・run・既定の解析は拒否する(実行はCore VM)。
                if requested != "core-v1":
                    raise ValueError(
                        f"unsupported or incompatible program profile: {marker!r} "
                        "(Core v1 IR is analyzed with --profile core-v1 only)"
                    )
                return "core-v1"
            if marker.name == "Assam Core" and marker.version == "draft":
                raise ValueError(DRAFT_REMOVED_MESSAGE)
            raise ValueError(f"unsupported or incompatible program profile: {marker!r}")
        if requested == "core":
            raise ValueError(DRAFT_REMOVED_MESSAGE)
        if requested not in {None, "full", "core-v1"}:
            raise ValueError(f"unknown ASSAM profile: {requested!r}")
        return requested or "full"

    # {"責務": "Programが命令定義に合うことを検査する", "処理": ["profileと印の整合を検査する", "labelの位置を検査する", "命令名・operandの数と種類を検査する"], "引数": ["program: 検査するProgram", "profile: 要求するprofile(省略可)"], "戻り値": [], "副作用": [], "エラー": ["不正はValueError"]}
    def validate(self, program: Program, *, profile: str | None = None) -> None:
        """Raise ValueError with instruction context if a program is invalid."""
        self.resolve_profile(program, profile)
        instruction_count = len(program.instructions)
        for label, index in program.labels.items():
            if not isinstance(label, str) or not label:
                raise ValueError(f"invalid label name: {label!r}")
            if (
                not isinstance(index, int)
                or isinstance(index, bool)
                or not 0 <= index < instruction_count
            ):
                raise ValueError(
                    f"label {label!r} points outside the program: {index!r}"
                )

        for index, instruction in enumerate(program.instructions):
            definition = self.definition(instruction.opcode)
            if definition is None:
                self._fail(index, instruction, f"unknown opcode {instruction.opcode!r}")
            expected = definition["operands"]
            if len(instruction.operands) != len(expected):
                self._fail(
                    index,
                    instruction,
                    f"expected {len(expected)} operands, got {len(instruction.operands)}",
                )
            for position, (role, operand) in enumerate(
                zip(expected, instruction.operands), 1
            ):
                if not self._valid_operand(role, operand, program):
                    self._fail(
                        index,
                        instruction,
                        f"operand {position} must be {role}, got {operand!r}",
                    )

    def _valid_operand(self, role: str, value, program: Program) -> bool:
        is_register = isinstance(value, Register)
        valid_register = is_register and value.index < self.register_count
        if role == "register":
            return valid_register
        if role in {"integer", "address"}:
            return isinstance(value, Immediate) or valid_register
        if role == "value":
            if isinstance(value, (Immediate, StringLiteral, Symbol)):
                return True
            return valid_register
        if role == "name":
            if isinstance(value, (Symbol, StringLiteral)):
                return True
            return valid_register
        if role == "target":
            if isinstance(value, Symbol):
                return value.name in program.labels
            return isinstance(value, Immediate) and 0 <= value.value < len(
                program.instructions
            )
        return False

    @staticmethod
    def _fail(index: int, instruction, reason: str) -> None:
        source = (
            f"line {instruction.source_line}, "
            if instruction.source_line is not None
            else ""
        )
        raise ValueError(
            f"{source}instruction {index} ({instruction.opcode}): {reason}"
        )
