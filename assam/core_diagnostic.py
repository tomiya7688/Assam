"""Core v1 textの診断1件。"""

from __future__ import annotations

from dataclasses import asdict, dataclass


# {"責務": "Core v1 textの診断1件を保持する", "フィールド": ["code: 互換契約となる診断コード", "message: 説明文(変更し得る)", "line: 1始まりの行番号", "column: 1始まりのcode point位置", "source_line: 該当行の原文(改行なし)"]}
@dataclass(frozen=True)
class CoreDiagnostic:
    code: str
    message: str
    line: int
    column: int
    source_line: str

    # {"責務": "診断を出力用の辞書にする", "処理": ["全フィールドをコピーする"], "引数": [], "戻り値": ["code, message, line, column, source_lineの辞書"], "副作用": [], "エラー": []}
    def to_dict(self) -> dict:
        return asdict(self)
