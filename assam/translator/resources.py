"""Core r0〜r31とターゲット資源(scratch・予約・ゼロ)の対応を保持する。"""

from __future__ import annotations

import re

from .expanded import FrameSlot
from .translation_error import TranslationError

_CORE_REGISTER = re.compile(r"r(0|[1-9][0-9]*)")
# ABIが予約するレジスタ。memory_limit: guest memory_bytesを保持する(Q12, PRO-25)
# 枠の固定スロット(Q20): r0の読みは常に0の枠、r0への書きは誰も読まない捨て枠。ABIが初期化する
FRAME_ZERO_OFFSET = -8
FRAME_SINK_OFFSET = -16
ABI_KEYS = (
    "memory_limit",
    "memory_base",
    "frame",
)  # memory_base: guest番地0のホスト番地(PRO-32)  # frame: Coreレジスタの枠の基底(PRO-30, schema v4)


# {"責務": "Coreレジスタからターゲットレジスタへの割当てを解決する", "フィールド": ["register_map: r1..r31 -> ターゲット名", "scratch: 変換が自由に使う名前", "reserved: Coreに使わない名前", "zero: r0を表すターゲット名(無ければNone)"], "副作用": [], "エラー": ["未割当てのCoreレジスタはTranslationError"]}
class ResourceMap:
    # {"責務": "資源表を作る", "処理": ["割当てと資源を保存", "ターゲット名の重複と予約との衝突を検査"], "引数": ["register_map: Core名からターゲット名への辞書", "scratch: scratch名の列", "reserved: 予約名の列", "zero: r0のターゲット名(省略可)"], "戻り値": [], "副作用": [], "エラー": ["重複・衝突・不正な名前でTranslationError"]}
    def __init__(
        self,
        register_map: dict[str, str],
        scratch=(),
        reserved=(),
        zero: str | None = None,
        abi: dict[str, str] | None = None,
    ) -> None:
        self.register_map = dict(register_map)
        self.scratch = tuple(scratch)
        self.reserved = tuple(reserved)
        self.zero = zero
        self.abi = dict(abi or {})
        self._check()

    # {"責務": "資源表の整合を検査する", "処理": ["Core名の形式を確認", "ターゲット名の重複を検査", "予約・scratchとの衝突を検査"], "引数": [], "戻り値": [], "副作用": [], "エラー": ["不整合でTranslationError"]}
    def _check(self) -> None:
        for core_name in self.register_map:
            if _CORE_REGISTER.fullmatch(core_name) is None or core_name == "r0":
                raise TranslationError(
                    f"register_map key must be r1..r31: {core_name!r}"
                )
        targets = (
            list(self.register_map.values()) + list(self.scratch) + list(self.reserved)
        )
        if self.zero is not None:
            targets.append(self.zero)
        if len(set(targets)) != len(targets):
            raise TranslationError(
                "target register names must be unique across register_map, scratch, reserved, zero"
            )
        if any(not isinstance(name, str) or not name for name in targets):
            raise TranslationError("target register names must be non-empty strings")
        for key, register in self.abi.items():
            if key not in ABI_KEYS:
                raise TranslationError(f"unknown ABI resource {key!r}")
            if register not in self.reserved:
                raise TranslationError(
                    f"ABI resource {key!r} must be a reserved register"
                )
        # 枠方式の表はCoreレジスタを写像しない(設計: ターゲット表現力 §4.8)
        if "frame" in self.abi and self.register_map:
            raise TranslationError(
                "a frame-mode resource map must not declare register_map"
            )

    # {"責務": "Core番号のレジスタを、ABI枠内のスロットとして解決する", "処理": ["枠が宣言されているか確認", "rnは枠の基底から8*(n-1)のオフセット", "r0は役割で分ける: 読みは0の枠(-8)、書きは捨て枠(-16)(Q20)"], "引数": ["index: Coreレジスタ番号", "access: 命令定義のオペランドのaccess(read/write)"], "戻り値": ["FrameSlot"], "副作用": [], "エラー": ["枠が無い場合はTranslationError"]}
    def frame_slot(self, index: int, access: str) -> FrameSlot:
        if "frame" not in self.abi:
            raise TranslationError("a core_slot reference needs resources.abi.frame")
        base = self.abi["frame"]
        if index == 0:
            return FrameSlot(
                base, FRAME_SINK_OFFSET if access == "write" else FRAME_ZERO_OFFSET
            )
        return FrameSlot(base, 8 * (index - 1))

    # {"責務": "Core r番号をターゲット名へ解決する", "処理": ["r0はzeroへ、それ以外はregister_mapから引く"], "引数": ["index: Coreレジスタ番号"], "戻り値": ["ターゲット名"], "副作用": [], "エラー": ["解決できない場合はTranslationError"]}
    def target_for(self, index: int) -> str:
        if index == 0:
            if self.zero is None:
                raise TranslationError(
                    "r0 needs a zero register: no resources.zero is declared"
                )
            return self.zero
        name = f"r{index}"
        if name not in self.register_map:
            raise TranslationError(f"Core register {name} is not mapped")
        return self.register_map[name]

    # {"責務": "ターゲット名が宣言された資源か判定する", "処理": ["割当て・scratch・予約・zeroの集合に含まれるか確認"], "引数": ["name: ターゲット名"], "戻り値": ["宣言済みならTrue"], "副作用": [], "エラー": []}
    def declares(self, name: str) -> bool:
        return name in set(self.register_map.values()) | set(self.scratch) | set(
            self.reserved
        ) | ({self.zero} if self.zero else set())
