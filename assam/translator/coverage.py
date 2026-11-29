"""対応表v2の網羅検査(L2): 全Core v1命令がsequenceかunsupportedで宣言されているかを見る。"""

from __future__ import annotations

from ..instruction_set import InstructionSet


# {"責務": "対応表が全Core v1命令を宣言しているか報告する", "処理": ["Core v1命令名の集合を得る", "対応表に無い命令を列挙", "sequence/unsupportedの件数を集計"], "引数": [], "戻り値": [], "副作用": [], "エラー": [], "補足": "意味の正しさは主張しない(L4の実行等価で別途検査)"}
class TranslationCoverage:
    # {"責務": "網羅検査器を作る", "処理": ["Core v1命令名の集合を保持"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def __init__(self) -> None:
        self._core_names = set(InstructionSet().core_v1_definitions())

    # {"責務": "対応表の網羅を報告する", "処理": ["宣言の無い命令を集める", "sequence・unsupportedの一覧を作る"], "引数": ["mapping: TargetMapping"], "戻り値": ["報告dict(missing, in_scope, unsupported)"], "副作用": [], "エラー": []}
    def report(self, mapping) -> dict:
        declared = set(mapping.variants)
        in_scope, unsupported = [], {}
        for name in sorted(declared):
            variants = mapping.variants[name]
            if all("unsupported" in variant for variant in variants):
                unsupported[name] = variants[0]["unsupported"]
            else:
                in_scope.append(name)
        return {
            "missing": sorted(self._core_names - declared),
            "in_scope": in_scope,
            "unsupported": unsupported,
        }
