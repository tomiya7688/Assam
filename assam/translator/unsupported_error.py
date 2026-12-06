"""対応表に無い・変換できないCore命令を明示する例外。"""

from __future__ import annotations

from .translation_error import TranslationError


# {"責務": "未対応のCore命令を、位置と理由つきで知らせる", "フィールド": ["opcode: Core命令名", "index: 命令index", "reason: 理由"], "副作用": [], "エラー": [], "補足": "未対応は黙って省かず、この例外で止める(設計: ターゲット変換 §2 unsupported)"}
class UnsupportedCoreInstruction(TranslationError):
    # {"責務": "未対応の例外を作る", "処理": ["命令・位置・理由を保存し、文面にする"], "引数": ["opcode: Core命令名", "index: 命令index", "reason: 理由"], "戻り値": [], "副作用": [], "エラー": []}
    def __init__(self, opcode: str, index: int, reason: str) -> None:
        self.opcode = opcode
        self.index = index
        self.reason = reason
        super().__init__(f"instruction {index} ({opcode}) is unsupported: {reason}")
