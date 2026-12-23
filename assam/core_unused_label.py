"""Core v1 textの未使用labelを見つけ、その定義行を取り除く（assam/core_unused_label.py と `assam core unused-labels`）。

純粋な関数で、入力はテキストだけを扱う。CLIは `assam core unused-labels` が find_unused_labels と strip_unused_labels を呼ぶ。
参照は core_tools.CATEGORIES["branch"] の命令（brz・brnz・jal）のsymbol operandだけを数える。jr は register を飛び先にするので参照には入らない。
プログラムの先頭（命令index 0）に置かれたlabelは、参照がなくてもエントリとして残す。
削除は1回だけ行う。削除後に新たに未使用になるlabelは、次の実行で検出する。
"""

from __future__ import annotations

from .core_tools import CATEGORIES, parse
from .ir import Symbol


# {"責務": "分岐命令のsymbol operandから、参照されているlabel名の集合を作る", "処理": ["命令を順に見る", "分岐の種類（CATEGORIES[\"branch\"]）の命令だけを対象にする", "Symbolのoperandの名前を集める"], "引数": ["program: 解析済みProgram"], "戻り値": ["参照されているlabel名のset"], "副作用": [], "エラー": []}
def _referenced_labels(program) -> set[str]:
    names = set()
    for instruction in program.instructions:
        if instruction.opcode not in CATEGORIES["branch"]:
            continue
        for operand in instruction.operands:
            if isinstance(operand, Symbol):
                names.add(operand.name)
    return names


# {"責務": "未参照のlabel名を、命令indexの順に返す", "処理": ["テキストを解析する", "分岐のsymbol参照を集める", "index 0のlabel（先頭のエントリ）を除く", "定義されていて参照のないlabel名を命令indexの順に並べる"], "引数": ["text: Core v1のテキスト（strまたはUTF-8のbytes）"], "戻り値": ["未使用labelの名前の一覧（命令indexの順）。無ければ空"], "副作用": [], "エラー": ["構文違反はCoreSyntaxError"]}
def find_unused_labels(text) -> list[str]:
    source = text.decode("utf-8") if isinstance(text, bytes) else text
    program = parse(source)
    referenced = _referenced_labels(program)
    return [
        name
        for name, index in sorted(program.labels.items(), key=lambda item: item[1])
        if index != 0 and name not in referenced
    ]


# {"責務": "未使用labelの定義行を取り除いたテキストを作る（他の行は変えない）", "処理": ["find_unused_labelsで未使用labelを求める", "行ごとに、コメントより前の部分が「name:」で未使用labelのものを除く", "残りの行を元の改行のまま連結する"], "引数": ["text: Core v1のテキスト（strまたはUTF-8のbytes）"], "戻り値": ["未使用labelの定義行を除いたテキスト。未使用labelが無ければ入力と同じ内容"], "副作用": [], "エラー": ["構文違反はCoreSyntaxError"]}
def strip_unused_labels(text) -> str:
    source = text.decode("utf-8") if isinstance(text, bytes) else text
    unused = set(find_unused_labels(source))
    if not unused:
        return source
    kept = []
    for line in source.splitlines(keepends=True):
        code = line.split(";", 1)[0].strip()
        if code.endswith(":") and code[:-1].strip() in unused:
            continue
        kept.append(line)
    return "".join(kept)
