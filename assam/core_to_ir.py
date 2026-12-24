"""派生命令を含むテキストをIR（JSON化できるdict）にする。

解析と基底への展開は既存の assam/assembler.py の assemble をそのまま使い、新しい展開規則は持たない。
派生名（例: sub）は基底命令の列へ展開されるため、IRには基底命令だけが残る。
IR からテキストへの変換は core_disasm.disassemble が担当する。
"""

from __future__ import annotations

from .assembler import assemble


# {"責務": "派生命令を含むテキストを、基底命令だけのIR（dict）にする", "処理": ["bytesならUTF-8で文字列にする", "spellingがshort以外ならValueErrorにする（assembleは短い表記のみ受ける）", "assembleで基底のProgramにする", "Program.to_dictでIR（dict）にする"], "引数": ["source: テキストまたはUTF-8のbytes", "spelling: 入力の表記（short のみ対応）"], "戻り値": ["IR（schema_version, instructions, labels, 必要なら profile を持つdict）"], "副作用": [], "エラー": ["構文違反はCoreSyntaxError", "spellingがshort以外の場合はValueError"]}
def text_to_ir(source, spelling: str = "short") -> dict:
    if spelling != "short":
        raise ValueError(f"spelling {spelling!r} は未対応です（short のみ対応）")
    text = source.decode("utf-8") if isinstance(source, bytes) else source
    return assemble(text).to_dict()
