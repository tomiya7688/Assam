"""対応表の`when`で使える述語(限定集合)。設計: ターゲット表現力 §4.2、ターゲット変換 §2。"""

from __future__ import annotations

from ..ir import Immediate, Register

# Core operandを見る述語(v2)と、ターゲット設定を見る述語(v3)
OPERAND_PREDICATES = ("imm_fits_signed", "same_register")
TARGET_PREDICATES = ("target_has", "target_is")
PREDICATE_NAMES = OPERAND_PREDICATES + TARGET_PREDICATES
IMMEDIATE_KINDS = {"immediate", "memory_offset", "trap_code", "helper_id"}
REGISTER_KINDS = {"register"}
# Coreの比較条件(PRO-26)。ターゲットの綴りはtarget.conditionsで宣言する
COND_NAMES = ("eq", "ne", "lt", "ge", "ltu", "geu")
# 表が参照できる機能名(Q10の初期一覧)。追加は設計PR
FEATURES = ("mul_high_signed", "mul_high_unsigned", "div_native", "div_by_zero_trap")
# ターゲット設定の鍵と許す値(target_isで参照する)
TARGET_SETTINGS = {
    "byte_order": ("little", "big"),
    "unaligned_access": ("native", "trap"),
    "branch_delay_slots": (0, 1),
}


# {"責務": "述語の宣言を検査し、評価可能な形にする", "処理": ["述語名が限定集合にあるか確認", "Core operandを見る述語の位置と種別を検査", "ターゲット設定を見る述語の名前と値を検査"], "フィールド": [], "副作用": [], "エラー": ["不正な宣言でValueError"]}
class PredicateEvaluator:
    # {"責務": "述語の宣言を検査して、評価可能な形にする", "処理": ["述語ごとに引数を検査"], "引数": ["when: 述語の宣言dict", "operand_kinds: Core命令のoperand種別の列", "where: 診断用の位置文字列"], "戻り値": ["検査済みの述語の列(名前, 引数)"], "副作用": [], "エラー": ["不正な宣言でValueError"]}
    @staticmethod
    def check_declaration(
        when, operand_kinds: list[str], where: str
    ) -> list[tuple[str, object]]:
        if not isinstance(when, dict):
            raise ValueError(f"{where}: when must be an object")
        checked = []
        for name, argument in when.items():
            if name not in PREDICATE_NAMES:
                raise ValueError(f"{where}: unknown predicate {name!r}")
            if name == "imm_fits_signed":
                if not isinstance(argument, dict) or set(argument) != {
                    "operand",
                    "bits",
                }:
                    raise ValueError(f"{where}: imm_fits_signed needs operand and bits")
                position, bits = argument["operand"], argument["bits"]
                if type(position) is not int or not 0 <= position < len(operand_kinds):
                    raise ValueError(
                        f"{where}: imm_fits_signed operand is out of range"
                    )
                if operand_kinds[position] not in IMMEDIATE_KINDS:
                    raise ValueError(
                        f"{where}: imm_fits_signed needs an immediate operand"
                    )
                if type(bits) is not int or not 1 <= bits <= 64:
                    raise ValueError(f"{where}: imm_fits_signed bits must be 1..64")
                checked.append((name, (position, bits)))
            elif name == "same_register":
                if not isinstance(argument, dict) or set(argument) != {"operands"}:
                    raise ValueError(f"{where}: same_register needs operands")
                pair = argument["operands"]
                if not isinstance(pair, list) or len(pair) != 2 or len(set(pair)) != 2:
                    raise ValueError(
                        f"{where}: same_register needs two distinct operand positions"
                    )
                for position in pair:
                    if type(position) is not int or not 0 <= position < len(
                        operand_kinds
                    ):
                        raise ValueError(
                            f"{where}: same_register operand is out of range"
                        )
                    if operand_kinds[position] not in REGISTER_KINDS:
                        raise ValueError(
                            f"{where}: same_register needs register operands"
                        )
                checked.append((name, tuple(pair)))
            elif name == "target_has":
                if not isinstance(argument, dict) or set(argument) != {"feature"}:
                    raise ValueError(f"{where}: target_has needs feature")
                if argument["feature"] not in FEATURES:
                    raise ValueError(
                        f"{where}: unknown feature {argument['feature']!r}"
                    )
                checked.append((name, argument["feature"]))
            else:
                if not isinstance(argument, dict) or len(argument) != 1:
                    raise ValueError(f"{where}: target_is needs exactly one setting")
                key, value = next(iter(argument.items()))
                if key not in TARGET_SETTINGS or value not in TARGET_SETTINGS[key]:
                    raise ValueError(
                        f"{where}: target_is {key!r}={value!r} is not a known setting"
                    )
                checked.append((name, (key, value)))
        return checked

    # {"責務": "検査済みの述語を実際のoperandとターゲット設定で評価する", "処理": ["すべての述語が真なら真"], "引数": ["checked: check_declarationの結果", "operands: 実際のCore operandの列", "target: ターゲット設定dict(features含む)"], "戻り値": ["真偽"], "副作用": [], "エラー": []}
    @staticmethod
    def holds(checked, operands, target) -> bool:
        for name, argument in checked:
            if name == "imm_fits_signed":
                position, bits = argument
                operand = operands[position]
                if not isinstance(operand, Immediate):
                    return False
                low, high = -(2 ** (bits - 1)), 2 ** (bits - 1) - 1
                if not low <= operand.value <= high:
                    return False
            elif name == "same_register":
                first, second = argument
                a, b = operands[first], operands[second]
                if not (
                    isinstance(a, Register)
                    and isinstance(b, Register)
                    and a.index == b.index
                ):
                    return False
            elif name == "target_has":
                if argument not in target["features"]:
                    return False
            else:
                key, value = argument
                if target[key] != value:
                    return False
        return True
