"""ターゲット命令列をCoreへ戻せないことを、位置と理由つきで知らせる例外。"""

from __future__ import annotations

from .translation_error import TranslationError


# {"責務": "戻せないターゲット命令の位置・opcode・理由を伝える", "フィールド": ["index: ターゲット列の位置", "opcode: 命令名", "reason: 理由"], "副作用": [], "エラー": [], "補足": "黙って省かない(設計: ターゲット逆変換 G3)"}
class UnliftableTargetInstruction(TranslationError):
    # {"責務": "例外を作る", "処理": ["位置・opcode・理由を保存し、文面にする"], "引数": ["index: 位置", "opcode: 命令名", "reason: 理由"], "戻り値": [], "副作用": [], "エラー": []}
    def __init__(self, index: int, opcode: str, reason: str) -> None:
        self.index = index
        self.opcode = opcode
        self.reason = reason
        super().__init__(
            f"target instruction {index} ({opcode}) cannot be lifted: {reason}"
        )
