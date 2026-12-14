"""対応表v2の網羅検査(L2): 全Core v1命令がsequenceかunsupportedで宣言されているかを見る。

命令の分類(registryのclassification)を使い、いずれかのvariantがunsupportedの通常(ordinary)命令を別に報告する。
"""

from __future__ import annotations

from ..instruction_set import InstructionSet


# {"責務": "対応表が全Core v1命令を宣言しているか報告する", "処理": ["Core v1命令の定義(分類を含む)を得る", "対応表に無い命令を列挙", "sequence/unsupportedの件数を集計", "いずれかのvariantがunsupportedで通常(ordinary)分類の命令を別に集める"], "引数": [], "戻り値": [], "副作用": [], "エラー": [], "補足": "意味の正しさは主張しない(L4の実行等価で別途検査)。abi_primitiveは例外として別扱い。unsupported_ordinaryはsupported/unsupportedの集計とは独立に判定する(先頭に空whenのunsupportedを足す抜け道を塞ぐため)"}
class TranslationCoverage:
    # {"責務": "網羅検査器を作る", "処理": ["Core v1命令の定義を保持し、命令名の集合を作る"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def __init__(self) -> None:
        self._definitions = InstructionSet().core_v1_definitions()
        self._core_names = set(self._definitions)

    # {"責務": "対応表の網羅を報告する", "処理": ["宣言の無い命令を集める", "全variantがunsupportedなら一覧に入れ、それ以外はin_scopeに入れる", "いずれかのvariantがunsupportedで分類がordinaryの命令を独立に集める(classification未指定はordinary)"], "引数": ["mapping: TargetMapping"], "戻り値": ["報告dict(missing, in_scope, unsupported, unsupported_ordinary)"], "副作用": [], "エラー": [], "補足": "unsupported_ordinaryは全variant判定と独立。先頭に空whenのunsupportedを足しても検出される"}
    def report(self, mapping) -> dict:
        declared = set(mapping.variants)
        in_scope, unsupported, unsupported_ordinary = [], {}, []
        for name in sorted(declared):
            variants = mapping.variants[name]
            if all("unsupported" in variant for variant in variants):
                unsupported[name] = variants[0]["unsupported"]
            else:
                in_scope.append(name)
            # 1つでもunsupportedのvariantがあれば、通常命令は必須ターゲットで未対応として扱う
            if any("unsupported" in variant for variant in variants):
                classification = self._definitions.get(name, {}).get(
                    "classification", "ordinary"
                )
                if classification == "ordinary":
                    unsupported_ordinary.append(name)
        return {
            "missing": sorted(self._core_names - declared),
            "in_scope": in_scope,
            "unsupported": unsupported,
            "unsupported_ordinary": unsupported_ordinary,
        }
