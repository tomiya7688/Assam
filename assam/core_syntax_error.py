"""Core v1 textを拒否するときの例外。"""

from __future__ import annotations

from .core_diagnostic import CoreDiagnostic


# {"責務": "Core v1 textの診断一覧を運ぶ例外", "フィールド": ["diagnostics: source順のCoreDiagnosticのtuple(1件以上)"]}
class CoreSyntaxError(ValueError):
    # {"責務": "診断一覧から例外を作る", "処理": ["診断を保持する", "件数と最初の診断をmessageにする"], "引数": ["diagnostics: 1件以上のCoreDiagnostic"], "戻り値": [], "副作用": [], "エラー": []}
    def __init__(self, diagnostics: list[CoreDiagnostic]) -> None:
        self.diagnostics = tuple(diagnostics)
        first = self.diagnostics[0]
        super().__init__(
            f"Core v1 source has {len(self.diagnostics)} diagnostic(s); first: "
            f"line {first.line}, column {first.column}: {first.code}: {first.message}"
        )
