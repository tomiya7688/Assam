"""対応表v2の網羅検査(L2): 全Core v1命令がsequenceかunsupportedで宣言されているかを見る。

命令の分類(registryのclassification)を使い、通常(ordinary)命令のunsupportedを別に報告する。
"""

from __future__ import annotations

from ..instruction_set import InstructionSet


# {"責務": "対応表が全Core v1命令を宣言しているか報告する", "処理": ["Core v1命令の定義(分類を含む)を得る", "対応表に無い命令を列挙", "sequence/unsupportedの件数を集計", "unsupportedのうち通常(ordinary)分類の命令を別に集める"], "引数": [], "戻り値": [], "副作用": [], "エラー": [], "補足": "意味の正しさは主張しない(L4の実行等価で別途検査)。abi_primitiveは例外として別扱い"}
class TranslationCoverage:
    # {"責務": "網羅検査器を作る", "処理": ["Core v1命令の定義を保持し、命令名の集合を作る"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def __init__(self) -> None:
        self._definitions = InstructionSet().core_v1_definitions()
        self._core_names = set(self._definitions)

    # {"責務": "対応表の網羅を報告する", "処理": ["宣言の無い命令を集める", "sequence・unsupportedの一覧を作る", "unsupportedかつordinaryの命令を集める(classification未指定はordinary)"], "引数": ["mapping: TargetMapping"], "戻り値": ["報告dict(missing, in_scope, unsupported, unsupported_ordinary)"], "副作用": [], "エラー": []}
    def report(self, mapping) -> dict:
        declared = set(mapping.variants)
        in_scope, unsupported, unsupported_ordinary = [], {}, []
        for name in sorted(declared):
            variants = mapping.variants[name]
            if all("unsupported" in variant for variant in variants):
                unsupported[name] = variants[0]["unsupported"]
                classification = self._definitions.get(name, {}).get(
                    "classification", "ordinary"
                )
                if classification == "ordinary":
                    unsupported_ordinary.append(name)
            else:
                in_scope.append(name)
        return {
            "missing": sorted(self._core_names - declared),
            "in_scope": in_scope,
            "unsupported": unsupported,
            "unsupported_ordinary": unsupported_ordinary,
        }
