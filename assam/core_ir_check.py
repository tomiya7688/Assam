"""Core v1のIR（JSON）の形を検査する（assam/core_ir_check.py の check_ir）。

純粋な関数で、入力はIR JSONに対応するdictを扱う。CLIは `assam core ir-check` が check_ir を呼ぶ。
検査は既存の ir.Program.from_dict をそのまま使う。新しいIRの解釈はしない。from_dict が投げる ValueError（json.JSONDecodeError も含む）を、不正の理由として返す。
"""

from __future__ import annotations

from .ir import Program


# {"責務": "IR JSONに対応するdictの形が正しいかを検査する", "処理": ["Program.from_dictで読む", "ValueErrorを捕まえて理由の文字列にする"], "引数": ["ir_dict: IR JSONに対応するdict"], "戻り値": ["{ok: bool, error: str|None}のdict。正しいときはok=True、error=None"], "副作用": [], "エラー": ["例外は外へ出さず、error に理由を入れて返す（不正の型はValueError）"]}
def check_ir(ir_dict) -> dict:
    try:
        Program.from_dict(ir_dict)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "error": None}
