"""Core v1 textの開発者向け操作（検査・整形・実行・追跡・統計・lint・記号・基底表・診断説明・差分）。

すべて純粋な関数で、入出力はテキストとdictだけを扱う。CLIは assam/cli.py の `core` 系コマンドがこれを呼ぶ。
診断の追加は行わない（構文の診断コードは互換契約。lintは別の名前空間 `lint.*` を使う）。
"""

from __future__ import annotations

import difflib

from .core_emitter import CoreEmitter
from .core_parser import CoreParser
from .core_trap import CoreTrap
from .core_vm import CoreVM
from .instruction_set import InstructionSet

BASIS_SIZE = 29

# 診断コードの説明（構文の互換契約と、IR検査のlabel_dangling）。
DIAGNOSTIC_EXPLANATIONS = {
    "core.syntax.unknown_opcode": "命令名がCore v1にない（派生命令もCoreのtextでは拒否する）",
    "core.syntax.operand_count": "operandの数が命令の定義と違う",
    "core.syntax.operand_kind": "operandの種類が命令の定義と違う（例: 即値を置くべき所にレジスタ）",
    "core.syntax.separator": "カンマや空白の区切りが文法に合わない",
    "core.syntax.register_range": "レジスタ番号が r0〜r31 の範囲外",
    "core.syntax.immediate_range": "即値が命令ごとの範囲の外",
    "core.syntax.label_duplicate": "同じlabelを2回定義している",
    "core.syntax.label_undefined": "定義のないlabelを参照している",
    "core.syntax.label_reserved": "予約語（レジスタ名・命令名）をlabelにしている",
    "core.syntax.line_form": "1行に複数の命令、末尾label、label名の書式違反など",
    "core.syntax.encoding": "BOM・不正なUTF-8・制御文字など、文字列の符号化違反",
    "core.profile.disallowed": "Core v1に許されない構文（文字列リテラルなど）",
    "core.syntax.label_dangling": "IR検査（core_program_check）だけで使う。labelがプログラム外を指す",
}

# lint の警告コードと説明（構文の診断とは別の名前空間）。
LINT_EXPLANATIONS = {
    "lint.unused_label": "どこからも参照されないlabel",
    "lint.unreachable": "直前が停止・trap・jr（戻り）で、labelもないため到達しない命令",
}


# {"責務": "テキストを解析してProgramにする（構文違反はCoreSyntaxError）", "処理": ["指定の表記のCoreParserで解析する"], "引数": ["source: str またはUTF-8のbytes", "spelling: 入力の表記（short または full）"], "戻り値": ["Program"], "副作用": [], "エラー": ["構文違反はCoreSyntaxError"]}
def parse(source, spelling: str = "short"):
    return CoreParser(spelling=spelling).parse(source)


# {"責務": "Core v1 textの構文を検査し、件数を返す", "処理": ["解析する", "命令数とlabel数を数える"], "引数": ["source: テキスト"], "戻り値": ["{ok, instructions, labels}"], "副作用": [], "エラー": ["構文違反はCoreSyntaxError"]}
def check(source) -> dict:
    program = parse(source)
    return {
        "ok": True,
        "instructions": len(program.instructions),
        "labels": len(program.labels),
    }


# {"責務": "Core v1 textを正規形に整形する", "処理": ["入力の表記で解析する", "出力の表記でcanonical textにする"], "引数": ["source: テキスト", "spelling: 出力の表記（short または full）", "input_spelling: 入力の表記"], "戻り値": ["整形後のテキスト"], "副作用": [], "エラー": ["構文違反はCoreSyntaxError"]}
def format_text(source, spelling: str = "short", input_spelling: str = "short") -> str:
    return CoreEmitter(spelling=spelling).emit(parse(source, input_spelling))


# {"責務": "Core v1 textをCoreVMで実行し、観測結果を返す", "処理": ["解析する", "CoreVMを作って実行する"], "引数": ["source: テキスト", "memory_bytes: メモリ量", "max_steps: 命令数の上限"], "戻り値": ["観測dict"], "副作用": [], "エラー": ["構文違反・検査違反はValueErrorまたはCoreSyntaxError"]}
def run(
    source, *, memory_bytes: int | None = None, max_steps: int | None = None
) -> dict:
    options = {}
    if memory_bytes is not None:
        options["memory_bytes"] = memory_bytes
    if max_steps is not None:
        options["max_steps"] = max_steps
    return CoreVM(parse(source), **options).run()


# {"責務": "命令ごとの実行経路（pcと命令名）を、停止・trap・上限まで記録する", "処理": ["VMを1命令ずつ進める", "実行前のpcと命令名を記録する", "trapは種別を記録して終える", "上限に達したら limit として終える"], "引数": ["source: テキスト", "max_steps: 命令数の上限"], "戻り値": ["記録の一覧（各要素は {step, pc, opcode}、最後にtrapかstatus）"], "副作用": [], "エラー": ["構文違反はCoreSyntaxError"]}
def trace(source, *, max_steps: int = 1000) -> list[dict]:
    program = parse(source)
    if not program.instructions:
        return [
            {
                "status": "trapped",
                "trap": CoreTrap("invalid_jump_target", target="0").as_dict(0),
            }
        ]
    vm = CoreVM(program, max_steps=max_steps)
    events: list[dict] = []
    for step in range(max_steps):
        pc = vm.pc
        events.append(
            {"step": step, "pc": pc, "opcode": program.instructions[pc].opcode}
        )
        try:
            if vm.step():
                events.append({"status": "halted"})
                return events
        except CoreTrap as exc:
            events.append({"status": "trapped", "trap": exc.as_dict(pc)})
            return events
    events.append({"status": "limit"})
    return events


# {"責務": "プログラムの統計（命令別の回数、基底の使用状況）を作る", "処理": ["命令名ごとに数える", "基底29命令のうち使われたものと使われないものを分ける"], "引数": ["source: テキスト"], "戻り値": ["統計dict"], "副作用": [], "エラー": ["構文違反はCoreSyntaxError"]}
def stats(source) -> dict:
    program = parse(source)
    counts: dict[str, int] = {}
    for instruction in program.instructions:
        counts[instruction.opcode] = counts.get(instruction.opcode, 0) + 1
    basis = sorted(InstructionSet().core_v1_definitions())
    return {
        "instructions": len(program.instructions),
        "labels": len(program.labels),
        "mnemonics": dict(sorted(counts.items())),
        "basis_used": sum(1 for name in basis if name in counts),
        "basis_total": len(basis),
        "basis_unused": [name for name in basis if name not in counts],
    }


# {"責務": "使われていないlabelを警告する", "処理": ["命令のSymbol参照を集める", "定義されたlabelで参照のないものを挙げる"], "引数": ["program: 解析済みProgram"], "戻り値": ["警告dictの一覧"], "副作用": [], "エラー": []}
def _unused_labels(program) -> list[dict]:
    referenced = {
        operand.name
        for instruction in program.instructions
        for operand in instruction.operands
        if hasattr(operand, "name")
    }
    warnings = []
    for name, index in sorted(program.labels.items(), key=lambda item: item[1]):
        if name not in referenced:
            line = program.instructions[index].source_line
            warnings.append({"code": "lint.unused_label", "line": line, "label": name})
    return warnings


# {"責務": "到達しない命令を警告する", "処理": ["直前が停止・trap・jrの命令で、labelがない命令を挙げる"], "引数": ["program: 解析済みProgram"], "戻り値": ["警告dictの一覧"], "副作用": [], "エラー": []}
def _unreachable(program) -> list[dict]:
    labelled = set(program.labels.values())
    warnings = []
    for index in range(1, len(program.instructions)):
        previous = program.instructions[index - 1].opcode
        if previous in {"halt", "trap", "jr"} and index not in labelled:
            warnings.append(
                {
                    "code": "lint.unreachable",
                    "line": program.instructions[index].source_line,
                    "opcode": program.instructions[index].opcode,
                }
            )
    return warnings


# {"責務": "Core v1 textにlint警告（未使用label・到達不能命令）を出す", "処理": ["解析する", "未使用labelと到達不能命令を集める", "行順に並べる"], "引数": ["source: テキスト"], "戻り値": ["警告dictの一覧（行順）"], "副作用": [], "エラー": ["構文違反はCoreSyntaxError"]}
def lint(source) -> list[dict]:
    program = parse(source)
    warnings = _unused_labels(program) + _unreachable(program)
    return sorted(warnings, key=lambda item: (item["line"] or 0, item["code"]))


# {"責務": "labelの一覧（名前・命令index・そのlabelが指す命令の行）を作る", "処理": ["labelを命令indexの順に並べる", "指す命令の行を付ける（ラベル行そのものではない）"], "引数": ["source: テキスト"], "戻り値": ["{label, index, line}の一覧"], "副作用": [], "エラー": ["構文違反はCoreSyntaxError"]}
def symbols(source) -> list[dict]:
    program = parse(source)
    return [
        {
            "label": name,
            "index": index,
            "instruction_line": program.instructions[index].source_line,
        }
        for name, index in sorted(program.labels.items(), key=lambda item: item[1])
    ]


# {"責務": "Core v1基底の命令表（命令名と各operandの種類・範囲）を作る", "処理": ["レジストリのCore v1定義を読む", "命令名順に並べる"], "引数": [], "戻り値": ["{mnemonic, operands}の一覧"], "副作用": [], "エラー": []}
def basis() -> list[dict]:
    definitions = InstructionSet().core_v1_definitions()
    rows = []
    for name in sorted(definitions):
        operands = []
        for operand in definitions[name]["operands"]:
            item = {"kind": operand["kind"]}
            if "min" in operand:
                item["min"] = operand["min"]
                item["max"] = operand["max"]
            operands.append(item)
        rows.append({"mnemonic": name, "operands": operands})
    return rows


# {"責務": "診断コードの説明を返す", "処理": ["構文の診断とlintの警告の表から探す"], "引数": ["code: 診断・警告のコード"], "戻り値": ["説明文。未知のコードならNone"], "副作用": [], "エラー": []}
def explain(code: str) -> str | None:
    return DIAGNOSTIC_EXPLANATIONS.get(code) or LINT_EXPLANATIONS.get(code)


# {"責務": "2つのCore v1 textの正規形の差分をunified diffで返す", "処理": ["両方を正規形にする", "行単位で差分を作る"], "引数": ["before: テキスト", "after: テキスト"], "戻り値": ["差分テキスト（同じなら空）"], "副作用": [], "エラー": ["構文違反はCoreSyntaxError"]}
def diff(before, after) -> str:
    left = format_text(before).splitlines(keepends=True)
    right = format_text(after).splitlines(keepends=True)
    return "".join(difflib.unified_diff(left, right, fromfile="before", tofile="after"))
