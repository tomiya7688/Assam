"""Core v1 textの分岐の飛び幅（分岐元の命令位置から分岐先labelの命令位置までの差）を報告する。

純粋な関数で、入力はテキストだけを扱う。CLIは `assam core label-distance` が label_distances と farthest を呼ぶ。
分岐は core_tools.CATEGORIES["branch"] の命令（brz・brnz・jal・jr）とし、labelを持つoperand（ir.Symbol）だけを飛び先として数える。jr は register を飛び先にするので対象外になる。
label の解決は core_tools.parse の結果（Program.labels）を使う。未定義labelの構文違反だけは、その名前を末尾に仮定義して解析し直し、距離を null にする。
"""

from __future__ import annotations

import re

from .core_syntax_error import CoreSyntaxError
from .core_tools import CATEGORIES, parse
from .ir import Symbol

# 未定義labelの診断コードと、診断文から名前を取り出す形（core_parser の文言に合わせる）
_UNDEFINED_CODE = "core.syntax.label_undefined"
_UNDEFINED_MESSAGE = re.compile(r"label '([^']+)' is not defined")


# {"責務": "未定義labelだけの構文違反を、その名前の仮定義を末尾に足して解析し直す", "処理": ["解析する", "診断が全て未定義labelなら名前を集める（他の診断は再送出する）", "名前ごとに「name:」と halt を末尾へ追記する", "追記したテキストを解析する"], "引数": ["program_text: Core v1のテキスト（strまたはUTF-8のbytes）"], "戻り値": ["(Program, 未定義labelの名前の集合)のtuple"], "副作用": [], "エラー": ["未定義label以外の構文違反、または追記後も解析できない場合はCoreSyntaxError"]}
def _parse_allowing_undefined(program_text):
    try:
        return parse(program_text), frozenset()
    except CoreSyntaxError as error:
        names = []
        for diagnostic in error.diagnostics:
            match = _UNDEFINED_MESSAGE.fullmatch(diagnostic.message)
            if diagnostic.code != _UNDEFINED_CODE or match is None:
                raise
            names.append(match.group(1))
    unresolved = dict.fromkeys(names)
    # 末尾への追記だけなので、元の命令の位置（pc）は変わらない
    suffix = "".join(f"{name}:\n    halt\n" for name in unresolved)
    if isinstance(program_text, bytes):
        separator = b"" if program_text.endswith(b"\n") else b"\n"
        text = program_text + separator + suffix.encode("utf-8")
    else:
        separator = "" if program_text.endswith("\n") else "\n"
        text = program_text + separator + suffix
    return parse(text), frozenset(unresolved)


# {"責務": "Core v1 textの分岐ごとに、分岐元から分岐先labelまでの命令数の差（符号付き）を求める", "処理": ["テキストを解析し、未定義labelは仮定義として扱う", "分岐の種類（CATEGORIES[\"branch\"]）の命令を命令順に集める", "labelを持つoperand（Symbol）を分岐先labelとする", "分岐先の命令位置から分岐元の命令位置を引いて distance とする", "未定義labelの分岐は distance を None にする"], "引数": ["program_text: Core v1のテキスト（strまたはUTF-8のbytes）"], "戻り値": ["[{from_pc, to_label, distance}]の一覧（命令の順）。distanceは int、解決できない場合は None"], "副作用": [], "エラー": ["未定義label以外の構文違反はCoreSyntaxError"]}
def label_distances(program_text) -> list[dict]:
    program, unresolved = _parse_allowing_undefined(program_text)
    branch_names = CATEGORIES["branch"]
    rows = []
    for pc, instruction in enumerate(program.instructions):
        if instruction.opcode not in branch_names:
            continue
        for operand in instruction.operands:
            if not isinstance(operand, Symbol):
                continue
            name = operand.name
            distance = None
            if name not in unresolved and name in program.labels:
                distance = program.labels[name] - pc
            rows.append({"from_pc": pc, "to_label": name, "distance": distance})
    return rows


# {"責務": "距離の報告を遠い順に並べ、先頭から上位件数だけ取り出す", "処理": ["解決できたものを|距離|の大きい順に並べる（同じ距離は命令順）", "解決できないもの（None）を後ろに続ける", "先頭からtop件を返す"], "引数": ["rows: label_distancesの戻り値", "top: 取り出す件数（1以上）"], "戻り値": ["rows の部分一覧（遠い順）"], "副作用": [], "エラー": ["top が1未満ならValueError"]}
def farthest(rows: list[dict], top: int) -> list[dict]:
    if type(top) is not int or top < 1:
        raise ValueError("top must be a positive integer")
    resolved = [row for row in rows if row["distance"] is not None]
    unresolved = [row for row in rows if row["distance"] is None]
    resolved.sort(key=lambda row: -abs(row["distance"]))
    return (resolved + unresolved)[:top]
