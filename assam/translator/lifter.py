"""ターゲット命令列を、対応表の順変換から導いた逆変換でCoreへ戻す。

戻した命令は、順変換の展開と完全一致するものだけ(設計: ターゲット逆変換 §3〜§4)。
"""

from __future__ import annotations

import re

from ..instruction_set import InstructionSet
from ..ir import Immediate, Instruction, Program, Register, Symbol
from .expanded import FrameSlot
from .resources import FRAME_SINK_OFFSET, FRAME_ZERO_OFFSET
from .expander import MappingExpander
from .predicates import IMMEDIATE_KINDS, REGISTER_KINDS
from .trap_ids import TrapIds
from .unliftable_error import UnliftableTargetInstruction

_QUALIFIED = re.compile(r"L[0-9]+\.")


# {"責務": "局所ラベルの接頭辞(命令index)を除いて比べられる形にする", "処理": ["L<数字>.の接頭辞を取り除く"], "引数": ["value: 比較する値"], "戻り値": ["正規化した値"], "副作用": [], "エラー": []}
def _normalize(value):
    if isinstance(value, str):
        return _QUALIFIED.sub("", value, count=1)
    return value


# {"責務": "表の順変換から導いた逆変換で、ターゲット命令列をCore Programへ戻す", "処理": ["各Core命令・variantを候補にする", "窓を照合して束縛を作る", "束縛から作ったCore命令を順変換で展開し、窓と完全一致したものだけ採る", "最長一致で進める"], "フィールド": ["mapping: 検査済みTargetMapping", "_expander: 順変換の展開器", "_registers: ターゲット名からCore番号"], "副作用": [], "エラー": ["戻せない位置はUnliftableTargetInstruction"]}
class TargetLifter:
    # {"責務": "逆変換器を作る", "処理": ["順変換の展開器を作る", "ターゲット名からCoreレジスタ番号の表を作る(零レジスタを含む)"], "引数": ["mapping: TargetMapping"], "戻り値": [], "副作用": [], "エラー": []}
    def __init__(self, mapping) -> None:
        self.mapping = mapping
        self._expander = MappingExpander(mapping)
        self._definitions = InstructionSet().core_v1_definitions()
        self._registers = {name: index for index, name in self._core_names()}
        zero = mapping.resources.zero
        if zero is not None:
            self._registers[zero] = 0

    # {"責務": "Core番号と対応するターゲット名の列を得る", "処理": ["register_mapを逆向きにたどる"], "引数": [], "戻り値": ["(Core番号, ターゲット名)の列"], "副作用": [], "エラー": []}
    def _core_names(self):
        for core_name, target_name in self.mapping.resources.register_map.items():
            yield int(core_name[1:]), target_name

    # {"責務": "ターゲット命令列をCore Programへ戻す", "処理": ["Core命令の境界にラベル位置が来るか確認", "各位置で最長の一致を探す", "一致しなければ理由つきで止める", "ラベル名を戻した位置に付ける"], "引数": ["items: ターゲット命令(opcodeとoperandsを持つ)の列", "label_positions: Coreラベル名から、ターゲット列の位置"], "戻り値": ["Core v1のProgram"], "副作用": [], "エラー": ["戻せない位置はUnliftableTargetInstruction"]}
    def lift(self, items, label_positions: dict[str, int]) -> Program:
        boundaries = {}
        for name, position in label_positions.items():
            boundaries.setdefault(position, []).append(name)
        instructions: list[Instruction] = []
        labels: dict[str, int] = {}
        position = 0
        while position < len(items):
            for name in boundaries.get(position, []):
                labels[name] = len(instructions)
            match = self._longest_match(items, position)
            if match is None:
                item = items[position]
                raise UnliftableTargetInstruction(
                    position,
                    item.opcode,
                    "no Core instruction in the table expands to this sequence",
                )
            instruction, length = match
            for inside in range(position + 1, position + length):
                if inside in boundaries:
                    raise UnliftableTargetInstruction(
                        inside,
                        items[inside].opcode,
                        "a Core label falls inside a lifted window",
                    )
            instructions.append(instruction)
            position += length
        for name, target in label_positions.items():
            if target == len(items):
                labels[name] = len(instructions)
        return Program(instructions, labels, InstructionSet.core_v1_profile_marker())

    # {"責務": "位置から始まる最長の一致を探す", "処理": ["各Core命令・variantの窓長を試す", "候補が完全一致すれば最長を採る"], "引数": ["items: ターゲット命令列", "position: 開始位置"], "戻り値": ["(Core命令, 窓長)、無ければNone"], "副作用": [], "エラー": []}
    def _longest_match(self, items, position):
        best = None
        for mnemonic, variants in self.mapping.variants.items():
            for variant in variants:
                if "sequence" not in variant:
                    continue
                length = len(variant["sequence"])
                if position + length > len(items):
                    continue
                instruction = self._candidate(
                    mnemonic, variant, items[position : position + length]
                )
                if instruction is not None and (best is None or length > best[1]):
                    best = (instruction, length)
        return best

    # {"責務": "1つのvariantを窓に照合し、完全一致するCore命令を作る", "処理": ["項目ごとに照合して、Core operandを束縛する", "束縛が揃わなければ不一致", "作ったCore命令を順変換で展開し、窓と正規化して比べる"], "引数": ["mnemonic: Core命令名", "variant: 検査済みvariant", "window: ターゲット命令の窓"], "戻り値": ["Core命令、一致しなければNone"], "副作用": [], "エラー": []}
    def _candidate(self, mnemonic: str, variant, window):
        kinds = [operand["kind"] for operand in self._definitions[mnemonic]["operands"]]
        slots: dict[int, object] = {}
        for step, item in zip(variant["sequence"], window):
            if not self._match_step(step, item, kinds, slots):
                return None
        operands = []
        for position, kind in enumerate(kinds):
            if position not in slots:
                return None
            value = slots[position]
            if kind in REGISTER_KINDS:
                operands.append(Register(value))
            elif kind in IMMEDIATE_KINDS:
                operands.append(Immediate(value))
            else:
                operands.append(Symbol(value))
        candidate = Instruction(mnemonic, tuple(operands))
        try:
            expanded = self._expander.expand_instruction(candidate, 0)
        except Exception:  # 展開できない候補は採らない
            return None
        if len(expanded) != len(window):
            return None
        for produced, item in zip(expanded, window):
            if (produced.opcode, tuple(map(_normalize, produced.operands))) != (
                item.opcode,
                tuple(map(_normalize, item.operands)),
            ):
                return None
        return candidate

    # {"責務": "1つの表の項目を1つのターゲット命令に照合し、Core operandの束縛を更新する", "処理": ["命令・label・trap・delay・abi_helperの形を分けて照合", "operand参照は束縛か値の一致で確かめる"], "引数": ["step: 検査済みの表の項目", "item: ターゲット命令", "kinds: Core operand種別", "slots: 束縛(位置→値、更新される)"], "戻り値": ["一致すればTrue"], "副作用": ["slotsを更新する"], "エラー": []}
    def _match_step(self, step, item, kinds, slots) -> bool:
        if "label" in step:
            return (
                item.opcode == "label" and _normalize(item.operands[0]) == step["label"]
            )
        if "exit" in step:
            return item.opcode == "assam_halt" and item.operands == ()
        if "index_jump" in step:
            return (
                item.opcode == "assam_index_jump"
                and len(item.operands) == 1
                and self._bind(step["index_jump"], item.operands[0], kinds, slots)
            )
        if "trap" in step:
            trap_id = TrapIds.id_of(step["trap"])
            if item.opcode != "assam_trap":
                return False
            if "operand" in step:
                return (
                    len(item.operands) == 2
                    and item.operands[0] == trap_id
                    and self._bind(step["operand"], item.operands[1], kinds, slots)
                )
            return item.operands == (trap_id,)
        if "delay" in step:
            return item.opcode == "nop" and item.operands == ()
        if "abi_helper" in step:
            return item.opcode == "assam_helper" and self._bind(
                step["abi_helper"], item.operands[0], kinds, slots
            )
        expected = (
            step["opcode"].replace(
                "{cond}", self.mapping.target["conditions"].get(step.get("cond"), "")
            )
            if "cond" in step
            else step["opcode"]
        )
        if expected != item.opcode or len(step["operands"]) != len(item.operands):
            return False
        return all(
            self._bind(ref, value, kinds, slots)
            for ref, value in zip(step["operands"], item.operands)
        )

    # {"責務": "operand参照と実際のターゲット値を照合し、Core operandを束縛する", "処理": ["core_reg・core_imm・core_labelは束縛(既存と矛盾すれば不一致)", "target_reg・scratch・imm・local_labelは値の一致で確かめる"], "引数": ["reference: 表の参照", "value: ターゲット側の値", "kinds: Core operand種別", "slots: 束縛"], "戻り値": ["一致すればTrue"], "副作用": ["slotsを更新する"], "エラー": []}
    def _bind(self, reference, value, kinds, slots) -> bool:
        kind = reference["kind"]
        if kind == "core_reg":
            if value not in self._registers:
                return False
            return _bind_slot(slots, reference["index"], self._registers[value])
        if kind == "core_slot":
            base = self.mapping.resources.abi.get("frame")
            if not isinstance(value, FrameSlot) or value.base != base:
                return False
            # r0の固定スロットは0へ戻す。役割の一致は、後の順変換との完全一致で確かめる
            if value.offset in (FRAME_ZERO_OFFSET, FRAME_SINK_OFFSET):
                return _bind_slot(slots, reference["index"], 0)
            if value.offset < 0 or value.offset % 8:
                return False
            return _bind_slot(slots, reference["index"], value.offset // 8 + 1)
        if kind == "core_imm":
            if type(value) is not int:
                return False
            return _bind_slot(slots, reference["index"], value)
        if kind == "core_label":
            if not isinstance(value, str):
                return False
            return _bind_slot(slots, reference["index"], value)
        if kind == "target_reg":
            return value == reference["name"]
        if kind == "scratch":
            return value == self.mapping.resources.scratch[reference["index"]]
        if kind == "imm":
            return value == reference["value"]
        if kind == "abi":
            return value == self.mapping.resources.abi.get(reference["name"])
        if kind == "cond":
            return value == self.mapping.target["conditions"].get(reference["name"])
        if kind == "local_label":
            return isinstance(value, str) and _normalize(value) == reference["name"]
        return False


# {"責務": "束縛を1つ作る。既に別の値で束縛されていれば失敗する", "処理": ["空ならセットし、同じ値ならTrue、違えばFalse"], "引数": ["slots: 束縛", "position: Core operandの位置", "value: 値"], "戻り値": ["成功ならTrue"], "副作用": ["slotsを更新する"], "エラー": []}
def _bind_slot(slots, position, value) -> bool:
    if position in slots:
        return slots[position] == value
    slots[position] = value
    return True
