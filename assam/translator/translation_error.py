"""変換の失敗(対応表の不整合・資源不足など)を表す例外。"""

from __future__ import annotations


# {"責務": "変換の失敗を例外として知らせる", "フィールド": [], "副作用": [], "エラー": [], "補足": "ValueErrorを継承し、CLIの既存の経路で扱えるようにする"}
class TranslationError(ValueError):
    pass
