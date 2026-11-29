"""Core v1 Programを対応表で記号的に展開する(encoderとは別の責務)。"""

from __future__ import annotations

from ..core_program_check import CoreProgramValidator
from ..ir import Immediate, Program, Register, Symbol
from .expanded import ExpandedInstruction
from .predicates import PredicateEvaluator
from .translation_error import TranslationError
from .unsupported_error import UnsupportedCoreInstruction


# {"責務": "Core命令をターゲット命令列へ記号的に展開する", "処理": ["Programを検査", "命令ごとに対応表のvariantを上から選ぶ", "sequenceの参照を実operandとresourcesで解決する"], "フィールド": ["mapping: 検査済みTargetMapping"], "副作用": [], "エラー": ["対応無し・variant不一致・未対応はUnsupportedCoreInstruction"]}
class MappingExpander:
    # {"責務": "expanderを初期化する", "処理": ["対応表を保存"], "引数": ["mapping: TargetMapping"], "戻り値": [], "副作用": [], "エラー": []}
    def __init__(self, mapping) -> None:
        self.mapping = mapping

    # {"責務": "Programを展開する", "処理": ["Core v1の検査", "各命令をexpand_instructionで展開して連結"], "引数": ["program: Core v1のProgram"], "戻り値": ["ExpandedInstructionの列"], "副作用": [], "エラー": ["検査違反・未対応でValueError/UnsupportedCoreInstruction"]}
    def expand(self, program: Program) -> list[ExpandedInstruction]:
        CoreProgramValidator().check(program)
        result: list[ExpandedInstruction] = []
        for index, instruction in enumerate(program.instructions):
            result.extend(self.expand_instruction(instruction, index))
        return result

    # {"責務": "1つのCore命令を展開する", "処理": ["対応表の命令を探す", "述語を満たす最初のvariantを選ぶ", "unsupportedなら理由つきで止める", "sequenceを解決する"], "引数": ["instruction: Core命令", "index: 命令index"], "戻り値": ["ExpandedInstructionの列"], "副作用": [], "エラー": ["UnsupportedCoreInstruction"]}
    def expand_instruction(self, instruction, index: int) -> list[ExpandedInstruction]:
        variants = self.mapping.variants.get(instruction.opcode)
        if variants is None:
            raise UnsupportedCoreInstruction(instruction.opcode, index, "no mapping in the target table")
        for variant in variants:
            if PredicateEvaluator.holds(variant["checked"], instruction.operands):
                break
        else:
            raise UnsupportedCoreInstruction(instruction.opcode, index, "no variant matches the operands")
        if "unsupported" in variant:
            raise UnsupportedCoreInstruction(instruction.opcode, index, variant["unsupported"])
        return [self._step(step, instruction, index) for step in variant["sequence"]]

    # {"責務": "sequenceの1項目を実operandで解決する", "処理": ["abi_helperは番号つきの項目にする", "命令はopcodeとoperandを解決する"], "引数": ["step: 検査済みの項目", "instruction: Core命令", "index: 命令index"], "戻り値": ["ExpandedInstruction"], "副作用": [], "エラー": ["解決不能でTranslationError"]}
    def _step(self, step, instruction, index: int) -> ExpandedInstruction:
        if "abi_helper" in step:
            helper = self._resolve(step["abi_helper"], instruction, index)
            return ExpandedInstruction("assam_helper", (helper,), index)
        operands = tuple(self._resolve(reference, instruction, index) for reference in step["operands"])
        return ExpandedInstruction(step["opcode"], operands, index)

    # {"責務": "operand参照を実際の値へ解決する", "処理": ["core_regは資源表で、core_immとimmは整数で、core_labelはlabel名で、scratchとtarget_regは名前で解決"], "引数": ["reference: 検査済みの参照", "instruction: Core命令", "index: 命令index"], "戻り値": ["ターゲット名・整数・label名のいずれか"], "副作用": [], "エラー": ["解決不能でTranslationError"]}
    def _resolve(self, reference, instruction, index: int):
        kind = reference["kind"]
        if kind == "core_reg":
            operand = instruction.operands[reference["index"]]
            if not isinstance(operand, Register):
                raise TranslationError(f"instruction {index} ({instruction.opcode}): expected a register")
            return self.mapping.resources.target_for(operand.index)
        if kind == "core_imm":
            operand = instruction.operands[reference["index"]]
            if not isinstance(operand, Immediate):
                raise TranslationError(f"instruction {index} ({instruction.opcode}): expected an immediate")
            return operand.value
        if kind == "core_label":
            operand = instruction.operands[reference["index"]]
            if not isinstance(operand, Symbol):
                raise TranslationError(f"instruction {index} ({instruction.opcode}): expected a label")
            return operand.name
        if kind == "target_reg":
            return reference["name"]
        if kind == "scratch":
            return self.mapping.resources.scratch[reference["index"]]
        return reference["value"]
