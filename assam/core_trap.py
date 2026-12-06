"""Core v1 の実行時trapを表す例外。"""

from __future__ import annotations


# {"責務": "Core v1の実行時trapを例外として運ぶ", "フィールド": ["kind: trap種別(互換契約の列挙値)", "info: 種別ごとの追加情報(pc以外)"], "副作用": [], "エラー": [], "補足": "trapした命令は副作用を残さない。VMは捕捉して観測結果にする"}
class CoreTrap(Exception):
    # {"責務": "trap例外を作る", "処理": ["種別と追加情報を保存"], "引数": ["kind: trap種別", "info: 追加情報のdict(pc以外)"], "戻り値": [], "副作用": [], "エラー": []}
    def __init__(self, kind: str, **info) -> None:
        super().__init__(kind)
        self.kind = kind
        self.info = info

    # {"責務": "観測JSONのtrap項目を作る", "処理": ["kindと追加情報を辞書化", "pcは呼出し側がVMで補う"], "引数": ["pc: trapした命令のindex"], "戻り値": ["{kind, pc, ...}のdict"], "副作用": [], "エラー": []}
    def as_dict(self, pc: int) -> dict:
        return {"kind": self.kind, "pc": pc, **self.info}
