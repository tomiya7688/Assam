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
def diff(before, after, *, ignore_labels: bool = False) -> str:
    left_text, right_text = format_text(before), format_text(after)
    if ignore_labels:
        left_text, right_text = strip_labels(left_text), strip_labels(right_text)
    left = left_text.splitlines(keepends=True)
    right = right_text.splitlines(keepends=True)
    return "".join(difflib.unified_diff(left, right, fromfile="before", tofile="after"))


# 命令の種類（統計の集計単位）。基底29命令のすべてがいずれかに入る。
CATEGORIES = {
    "arithmetic": {
        "const",
        "add",
        "mul",
        "mulhu",
        "mulhs",
        "divu",
        "divs",
        "and",
        "xor",
        "shl",
        "shr",
    },
    "memory": {
        "ld8u",
        "ld8s",
        "ld16u",
        "ld16s",
        "ld32u",
        "ld32s",
        "ld64",
        "st8",
        "st16",
        "st32",
        "st64",
    },
    "branch": {"brz", "brnz", "jal", "jr"},
    "control": {"halt", "trap", "hcall"},
}


# {"責務": "命令の回数を種類ごとに集計する", "処理": ["命令名の回数を種類の表へ振り分ける", "どの種類にも入らない命令は other に入れる"], "引数": ["mnemonics: 命令名から回数への辞書"], "戻り値": ["種類から回数への辞書"], "副作用": [], "エラー": []}
def count_by_category(mnemonics: dict) -> dict:
    result = {name: 0 for name in CATEGORIES}
    result["other"] = 0
    for opcode, count in mnemonics.items():
        category = next(
            (k for k, members in CATEGORIES.items() if opcode in members), "other"
        )
        result[category] += count
    return result


# {"責務": "基底命令表をMarkdownの表にする（文書へ貼る用）", "処理": ["basis()の行を表にする"], "引数": [], "戻り値": ["Markdownの表のテキスト"], "副作用": [], "エラー": []}
def basis_markdown() -> str:
    lines = ["| 命令 | operand |", "| --- | --- |"]
    for row in basis():
        kinds = ", ".join(operand["kind"] for operand in row["operands"])
        lines.append(f"| `{row['mnemonic']}` | {kinds} |")
    return "\n".join(lines) + "\n"


# {"責務": "explainで説明できる全コードを、コード順の一覧にする", "処理": ["構文とlintの説明表を合わせて並べる"], "引数": [], "戻り値": ["(コード, 説明)の一覧"], "副作用": [], "エラー": []}
def all_explanations() -> list[tuple[str, str]]:
    merged = {**DIAGNOSTIC_EXPLANATIONS, **LINT_EXPLANATIONS}
    return sorted(merged.items())


# {"責務": "未使用labelだけを、命令indexの順に返す", "処理": ["symbolsを作り、参照のあるlabelを除く"], "引数": ["source: テキスト"], "戻り値": ["{label, index, instruction_line}の一覧"], "副作用": [], "エラー": ["構文違反はCoreSyntaxError"]}
def unused_symbols(source) -> list[dict]:
    program = parse(source)
    unused = {item["label"] for item in _unused_labels(program)}
    return [item for item in symbols(source) if item["label"] in unused]


# {"責務": "canonical textからlabel定義の行を除く（label名だけの違いを無視する差分に使う）", "処理": ["末尾が:の行を除く"], "引数": ["text: 正規形のテキスト"], "戻り値": ["label定義行を除いたテキスト"], "副作用": [], "エラー": []}
def strip_labels(text: str) -> str:
    return "".join(
        line
        for line in text.splitlines(keepends=True)
        if not line.rstrip("\r\n").endswith(":")
    )


# {"責務": "fmt --check用に、テキストが正規形と一致するかを返す", "処理": ["正規形と比べる"], "引数": ["source: テキスト"], "戻り値": ["一致すればTrue"], "副作用": [], "エラー": ["構文違反はCoreSyntaxError"]}
def is_formatted(source) -> bool:
    text = source.decode("utf-8") if isinstance(source, bytes) else source
    return format_text(source) == text


# {"責務": "Core v1 textを実行し、観測と実行後のVMを返す（ダンプ用）", "処理": ["解析する", "セグメントつきでCoreVMを作って実行する"], "引数": ["source: テキスト", "memory_bytes: メモリ量", "max_steps: 上限", "segments: 初期メモリのsegment一覧"], "戻り値": ["(観測dict, CoreVM)"], "副作用": [], "エラー": ["構文・検査・segmentの違反はValueError"]}
def run_with_vm(
    source,
    *,
    memory_bytes: int | None = None,
    max_steps: int | None = None,
    segments=(),
):
    options = {"segments": list(segments)}
    if memory_bytes is not None:
        options["memory_bytes"] = memory_bytes
    if max_steps is not None:
        options["max_steps"] = max_steps
    vm = CoreVM(parse(source), **options)
    return vm.run(), vm


# {"責務": "実行後のレジスタ値を10進の一覧にする", "処理": ["r0〜r31の値を番号つきで並べる"], "引数": ["vm: 実行後のCoreVM"], "戻り値": ["{register, value}の一覧"], "副作用": [], "エラー": []}
def register_values(vm) -> list[dict]:
    return [
        {"register": index, "value": value} for index, value in enumerate(vm.registers)
    ]


# {"責務": "メモリの範囲を16進の行にする（16バイトずつ）", "処理": ["範囲を16バイトごとに区切る", "アドレスと16進の列を行にする"], "引数": ["vm: CoreVM", "start: 開始アドレス", "length: バイト数"], "戻り値": ["行のリスト"], "副作用": [], "エラー": ["範囲がメモリの外ならValueError"]}
def memory_hexdump(vm, start: int, length: int) -> list[str]:
    if start < 0 or length < 0 or start + length > vm.memory.size:
        raise ValueError(
            f"memory range {start}+{length} is outside 0..{vm.memory.size}"
        )
    data = bytes(vm.memory.data[start : start + length])
    rows = []
    for offset in range(0, len(data), 16):
        chunk = data[offset : offset + 16]
        rows.append(f"{start + offset:08x}: " + " ".join(f"{b:02x}" for b in chunk))
    return rows


# {"責務": "N命令だけ実行した時点の観測を返す（停止・trapなら途中で止まる）", "処理": ["VMをN回まで進める", "halt・trapなら、その状態で止める", "止まらなければstatus=runningにする"], "引数": ["source: テキスト", "steps: 実行する命令数"], "戻り値": ["観測dict"], "副作用": [], "エラー": ["構文・検査違反はValueError"]}
def step_state(source, steps: int) -> dict:
    from .core_trap import CoreTrap as _Trap

    vm = CoreVM(parse(source), max_steps=max(steps, 1))
    if not vm.program.instructions:
        return vm.observe("halted")
    for _ in range(steps):
        try:
            if vm.step():
                return vm.observe("halted")
        except _Trap as exc:
            vm.trap = exc.as_dict(vm.pc)
            return vm.observe("trapped")
    return vm.observe("running")


# {"責務": "観測を1行のJSON向けに整える（キー順を固定する）", "処理": ["観測のキーを既定の順に並べ直す"], "引数": ["observation: 観測dict"], "戻り値": ["並べ直したdict"], "副作用": [], "エラー": []}
def compact_observation(observation: dict) -> dict:
    order = ("status", "registers", "memory_sha256", "trap")
    return {key: observation[key] for key in order if key in observation}


# {"責務": "派生命令を含むアセンブラのテキストを、基底のCore v1 textにする（正規形）", "処理": ["assembleで派生命令を展開する", "CoreEmitterで正規形にする"], "引数": ["source: 派生命令を含むテキスト"], "戻り値": ["基底命令だけの正規形テキスト"], "副作用": [], "エラー": ["構文違反はCoreSyntaxError"]}
def assemble_text(source) -> str:
    from .assembler import assemble

    return CoreEmitter().emit(assemble(source))


# {"責務": "派生命令の一覧（名前と各オペランドの種類）を作る", "処理": ["derived_operand_kinds表を名前順に並べる"], "引数": [], "戻り値": ["{name, operands}の一覧"], "副作用": [], "エラー": []}
def derived_table() -> list[dict]:
    from .derived import derived_operand_kinds

    kinds = derived_operand_kinds()
    return [{"name": name, "operands": kinds[name]} for name in sorted(kinds)]


# {"責務": "派生命令を含むテキストを展開してから実行し、観測を返す", "処理": ["assembleで展開する", "CoreVMで実行する"], "引数": ["source: 派生命令を含むテキスト", "max_steps: 上限"], "戻り値": ["観測dict"], "副作用": [], "エラー": ["構文・検査違反はCoreSyntaxError"]}
def run_assembled(source, *, max_steps: int = 10000) -> dict:
    from .assembler import assemble

    return CoreVM(assemble(source), max_steps=max_steps).run()


# {"責務": "1つのレジスタの値が変わった命令を、実行順に記録する（watch）", "処理": ["VMを1命令ずつ進める", "対象レジスタの前後の値が違えば記録する", "halt・trap・上限で止める"], "引数": ["source: テキスト", "register: 見るレジスタ番号", "max_steps: 上限"], "戻り値": ["{step, pc, before, after}の一覧"], "副作用": [], "エラー": ["構文・検査違反はCoreSyntaxError、レジスタ番号が範囲外ならValueError"]}
def watch(source, register: int, *, max_steps: int = 1000) -> list[dict]:
    if not 0 <= register < 32:
        raise ValueError(f"register must be 0..31, got {register}")
    vm = CoreVM(parse(source), max_steps=max_steps)
    changes = []
    previous = vm.registers[register]
    for step in range(max_steps):
        pc = vm.pc
        try:
            halted = vm.step()
        except CoreTrap:
            break
        current = vm.registers[register]
        if current != previous:
            changes.append(
                {
                    "step": step,
                    "pc": pc,
                    "before": str(previous),
                    "after": str(current),
                }
            )
            previous = current
        if halted:
            break
    return changes


# {"責務": "指定した命令indexに、最初に到達するまで実行する（breakpoint）", "処理": ["実行の前にpcを見る", "一致すれば止める", "halt・trap・上限で止める"], "引数": ["source: テキスト", "pc: 止めたい命令index", "max_steps: 上限"], "戻り値": ["{hit, steps, registers}"], "副作用": [], "エラー": ["構文・検査違反はCoreSyntaxError、pcが範囲外ならValueError"]}
def run_until_pc(source, pc: int, *, max_steps: int = 1000) -> dict:
    vm = CoreVM(parse(source), max_steps=max_steps)
    if not 0 <= pc < len(vm.program.instructions):
        raise ValueError(f"pc must be 0..{len(vm.program.instructions) - 1}, got {pc}")
    for steps in range(max_steps):
        if vm.pc == pc:
            return {"hit": True, "steps": steps, "registers": register_values(vm)}
        try:
            if vm.step():
                break
        except CoreTrap:
            break
    return {"hit": False, "steps": steps, "registers": register_values(vm)}


# {"責務": "2つのテキストの実行結果（観測）を比べ、違う項目を返す", "処理": ["両方をCoreVMで実行する", "status・memory_sha256・trapを比べる", "レジスタは違う番号を集める"], "引数": ["before: テキスト", "after: テキスト", "max_steps: 上限"], "戻り値": ["{same, differences, registers}"], "副作用": [], "エラー": ["構文・検査違反はCoreSyntaxError"]}
def compare_observations(before, after, *, max_steps: int = 1000) -> dict:
    left = run_with_vm(before, max_steps=max_steps)[0]
    right = run_with_vm(after, max_steps=max_steps)[0]
    differences = [
        key
        for key in ("status", "memory_sha256", "trap")
        if left.get(key) != right.get(key)
    ]
    changed = [
        index
        for index, (x, y) in enumerate(zip(left["registers"], right["registers"]))
        if x != y
    ]
    if changed:
        differences.append("registers")
    return {
        "same": not differences,
        "differences": differences,
        "registers": changed,
    }
