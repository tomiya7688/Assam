"""Core v1 Programを対応表で記号的に展開する(encoderとは別の責務)。"""

from __future__ import annotations

from ..core_program_check import CoreProgramValidator
from ..instruction_set import InstructionSet
from ..ir import Immediate, Program, Register, Symbol
from ..runtime_helpers import check_helper_numbers
from .expanded import ExpandedInstruction
from .helper_abi import expand_with_helpers
from .predicates import PredicateEvaluator
from .translation_error import TranslationError
from .trap_ids import TrapIds
from .unsupported_error import UnsupportedCoreInstruction


# {"責務": "Core命令をターゲット命令列へ記号的に展開する", "処理": ["Programを検査", "命令ごとに対応表のvariantを上から選ぶ", "sequenceの項目と参照を実operandとresourcesで解決する", "ラベル名は元の命令indexで一意にする"], "フィールド": ["mapping: 検査済みTargetMapping"], "副作用": [], "エラー": ["対応無し・variant不一致・未対応はUnsupportedCoreInstruction"]}
class MappingExpander:
    # {"責務": "expanderを初期化する", "処理": ["対応表を保存", "登録helper番号を検査してfrozensetにする"], "引数": ["mapping: TargetMapping", "helpers: 登録するhelper番号の列(省略時は空=unknown_helper trapのまま)"], "戻り値": [], "副作用": [], "エラー": ["helper番号の不正・未実装・重複はValueError"]}
    def __init__(self, mapping, helpers=()) -> None:
        self.mapping = mapping
        self.helpers = check_helper_numbers(helpers)
        # Core命令ごとのオペランドのaccess(read/write)。r0の枠を役割で選ぶ(Q20)
        self._access = {
            name: [o.get("access") for o in d["operands"]]
            for name, d in InstructionSet().core_v1_definitions().items()
        }

    # {"責務": "Programを展開する", "処理": ["Core v1の検査", "各命令を、登録helperのhcallはABIで下ろし、それ以外はexpand_instructionで展開して連結"], "引数": ["program: Core v1のProgram"], "戻り値": ["ExpandedInstructionの列"], "副作用": [], "エラー": ["検査違反・未対応でValueError/UnsupportedCoreInstruction"]}
    def expand(self, program: Program) -> list[ExpandedInstruction]:
        CoreProgramValidator().check(program)
        result: list[ExpandedInstruction] = []
        count = len(program.instructions)
        for index, instruction in enumerate(program.instructions):
            result.extend(
                expand_with_helpers(self, instruction, index, count, self.helpers)
            )
        return result

    # {"責務": "1つのCore命令を展開する", "処理": ["対応表の命令を探す", "述語(Core operandとターゲット設定)を満たす最初のvariantを選ぶ", "unsupportedなら理由つきで止める", "sequenceを解決する"], "引数": ["instruction: Core命令", "index: 命令index"], "戻り値": ["ExpandedInstructionの列"], "副作用": [], "エラー": ["UnsupportedCoreInstruction"]}
    def expand_instruction(self, instruction, index: int) -> list[ExpandedInstruction]:
        variants = self.mapping.variants.get(instruction.opcode)
        if variants is None:
            raise UnsupportedCoreInstruction(
                instruction.opcode, index, "no mapping in the target table"
            )
        for variant in variants:
            if PredicateEvaluator.holds(
                variant["checked"], instruction.operands, self.mapping.target
            ):
                break
        else:
            raise UnsupportedCoreInstruction(
                instruction.opcode, index, "no variant matches the operands and target"
            )
        if "unsupported" in variant:
            raise UnsupportedCoreInstruction(
                instruction.opcode, index, variant["unsupported"]
            )
        return [self._step(step, instruction, index) for step in variant["sequence"]]

    # {"責務": "sequenceの1項目を実際の値へ展開する", "処理": ["labelは命令indexで一意な名前にする", "trapはABI trap helperの呼出しにする", "delayは遅延スロットのnop", "abi_helperは番号つきの項目", "命令はopcodeとoperandを解決する"], "引数": ["step: 検査済みの項目", "instruction: Core命令", "index: 命令index"], "戻り値": ["ExpandedInstruction"], "副作用": [], "エラー": ["解決不能でTranslationError"]}
    def _step(self, step, instruction, index: int) -> ExpandedInstruction:
        if "label" in step:
            return ExpandedInstruction(
                "label", (_qualified(index, step["label"]),), index
            )
        if "exit" in step:
            return ExpandedInstruction("assam_halt", (), index)
        if "index_jump" in step:
            return ExpandedInstruction(
                "assam_index_jump",
                (self._resolve(step["index_jump"], instruction, index),),
                index,
            )
        if "trap" in step:
            arguments = (TrapIds.id_of(step["trap"]),)
            if "operand" in step:
                arguments += (self._resolve(step["operand"], instruction, index),)
            return ExpandedInstruction("assam_trap", arguments, index)
        if "delay" in step:
            return ExpandedInstruction("nop", (), index)
        if "abi_helper" in step:
            helper = self._resolve(step["abi_helper"], instruction, index)
            return ExpandedInstruction("assam_helper", (helper,), index)
        operands = tuple(
            self._resolve(reference, instruction, index)
            for reference in step["operands"]
        )
        return ExpandedInstruction(self._opcode(step), operands, index)

    # {"責務": "命令名テンプレートの{cond}を、targetの綴りで置き換える", "処理": ["cond鍵が無ければ命令名のまま", "あれば条件の綴りに置換"], "引数": ["step: 検査済みの項目"], "戻り値": ["ターゲット命令名"], "副作用": [], "エラー": []}
    def _opcode(self, step) -> str:
        if "cond" not in step:
            return step["opcode"]
        return step["opcode"].replace(
            "{cond}", self.mapping.target["conditions"][step["cond"]]
        )

    # {"責務": "operand参照を実際の値へ解決する", "処理": ["core_regは資源表で、core_immとimmは整数で、core_labelはlabel名で、scratchとtarget_regは名前で解決", "local_labelは命令indexで一意な名前にする"], "引数": ["reference: 検査済みの参照", "instruction: Core命令", "index: 命令index"], "戻り値": ["ターゲット名・整数・label名のいずれか"], "副作用": [], "エラー": ["解決不能でTranslationError"]}
    def _resolve(self, reference, instruction, index: int):
        kind = reference["kind"]
        if kind == "core_reg":
            operand = instruction.operands[reference["index"]]
            if not isinstance(operand, Register):
                raise TranslationError(
                    f"instruction {index} ({instruction.opcode}): expected a register"
                )
            return self.mapping.resources.target_for(operand.index)
        if kind == "core_slot":
            operand = instruction.operands[reference["index"]]
            if not isinstance(operand, Register):
                raise TranslationError(
                    f"instruction {index} ({instruction.opcode}): expected a register"
                )
            return self.mapping.resources.frame_slot(
                operand.index, self._access[instruction.opcode][reference["index"]]
            )
        if kind == "next_index":
            return index + 1
        if kind == "core_imm":
            operand = instruction.operands[reference["index"]]
            if not isinstance(operand, Immediate):
                raise TranslationError(
                    f"instruction {index} ({instruction.opcode}): expected an immediate"
                )
            return operand.value
        if kind == "core_label":
            operand = instruction.operands[reference["index"]]
            if not isinstance(operand, Symbol):
                raise TranslationError(
                    f"instruction {index} ({instruction.opcode}): expected a label"
                )
            return operand.name  # Coreのラベルは元から一意なので修飾しない
        if kind == "local_label":
            return _qualified(index, reference["name"])
        if kind == "target_reg":
            return reference["name"]
        if kind == "abi":
            return self.mapping.resources.abi[reference["name"]]
        if kind == "cond":
            return self.mapping.target["conditions"][reference["name"]]
        if kind == "scratch":
            return self.mapping.resources.scratch[reference["index"]]
        return reference["value"]


# {"責務": "表の局所ラベル名を、元の命令indexで一意な名前にする", "処理": ["接頭辞L<index>.を付ける"], "引数": ["index: 命令index", "name: 表の中のラベル名"], "戻り値": ["一意なラベル名"], "副作用": [], "エラー": []}
def _qualified(index: int, name: str) -> str:
    return f"L{index}.{name}"
