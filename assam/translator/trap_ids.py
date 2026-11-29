"""Core trap種別とABI trap helperの番号(Q8の既定値)。"""

from __future__ import annotations

# 番号は互換契約。追加は末尾に限る(設計: ターゲット表現力 Q8)
TRAP_IDS = {
    "div_by_zero": 0,
    "memory_out_of_range": 1,
    "invalid_jump_target": 2,
    "unknown_helper": 3,
    "explicit": 4,
}


# {"責務": "trap種別からABI trap helperの番号を得る", "処理": ["表から番号を引く"], "引数": ["kind: Core trap種別"], "戻り値": ["番号"], "副作用": [], "エラー": ["未知の種別はKeyError"]}
class TrapIds:
    @staticmethod
    def id_of(kind: str) -> int:
        return TRAP_IDS[kind]
