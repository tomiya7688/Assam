"""対応表の`when`で使える述語(限定集合)。設計: ターゲット変換 §2。"""

from __future__ import annotations

from ..ir import Immediate, Register

# 追加は設計PRで行う。ループ・変数・任意式は入れない。
PREDICATE_NAMES = ("imm_fits_signed", "same_register")
IMMEDIATE_KINDS = {"immediate", "memory_offset", "trap_code", "helper_id"}
REGISTER_KINDS = {"register"}


# {"責務": "述語の宣言を検査し、Core命令の実際のoperandで評価する", "処理": ["宣言の形と参照位置を検査", "実operandで真偽を求める"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
class PredicateEvaluator:
    # {"責務": "述語の宣言を検査して、評価可能な形にする", "処理": ["述語名が限定集合にあるか確認", "各述語の引数を検査"], "引数": ["when: 述語の宣言dict", "operand_kinds: Core命令のoperand種別の列", "where: 診断用の位置文字列"], "戻り値": ["検査済みの述語の列"], "副作用": [], "エラー": ["不正な宣言でValueError"]}
    @staticmethod
    def check_declaration(when, operand_kinds: list[str], where: str) -> list[tuple[str, object]]:
        if not isinstance(when, dict):
            raise ValueError(f"{where}: when must be an object")
        checked = []
        for name, argument in when.items():
            if name not in PREDICATE_NAMES:
                raise ValueError(f"{where}: unknown predicate {name!r}")
            if name == "imm_fits_signed":
                if not isinstance(argument, dict) or set(argument) != {"operand", "bits"}:
                    raise ValueError(f"{where}: imm_fits_signed needs operand and bits")
                position, bits = argument["operand"], argument["bits"]
                if type(position) is not int or not 0 <= position < len(operand_kinds):
                    raise ValueError(f"{where}: imm_fits_signed operand is out of range")
                if operand_kinds[position] not in IMMEDIATE_KINDS:
                    raise ValueError(f"{where}: imm_fits_signed needs an immediate operand")
                if type(bits) is not int or not 1 <= bits <= 64:
                    raise ValueError(f"{where}: imm_fits_signed bits must be 1..64")
                checked.append((name, (position, bits)))
            else:
                if not isinstance(argument, dict) or set(argument) != {"operands"}:
                    raise ValueError(f"{where}: same_register needs operands")
                pair = argument["operands"]
                if not isinstance(pair, list) or len(pair) != 2 or len(set(pair)) != 2:
                    raise ValueError(f"{where}: same_register needs two distinct operand positions")
                for position in pair:
                    if type(position) is not int or not 0 <= position < len(operand_kinds):
                        raise ValueError(f"{where}: same_register operand is out of range")
                    if operand_kinds[position] not in REGISTER_KINDS:
                        raise ValueError(f"{where}: same_register needs register operands")
                checked.append((name, tuple(pair)))
        return checked

    # {"責務": "検査済みの述語を実operandで評価する", "処理": ["すべての述語が真なら真"], "引数": ["checked: check_declarationの結果", "operands: 実際のCore operandの列"], "戻り値": ["真偽"], "副作用": [], "エラー": []}
    @staticmethod
    def holds(checked, operands) -> bool:
        for name, argument in checked:
            if name == "imm_fits_signed":
                position, bits = argument
                operand = operands[position]
                if not isinstance(operand, Immediate):
                    return False
                low, high = -(2 ** (bits - 1)), 2 ** (bits - 1) - 1
                if not low <= operand.value <= high:
                    return False
            else:
                first, second = argument
                a, b = operands[first], operands[second]
                if not (isinstance(a, Register) and isinstance(b, Register) and a.index == b.index):
                    return False
        return True
