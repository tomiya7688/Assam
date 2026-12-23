"""Core v1の分岐網羅の報告。conformanceケースを実行し、分岐命令の両経路が通ったかを数える。

既存のCoreVMを1命令ずつ進め、brz・brnzの実行前のレジスタ値から分岐の成否を決める。VMは変更しない。
"""

from __future__ import annotations

import json

from .core_parser import CoreParser
from .core_trap import CoreTrap
from .core_vm import DEFAULT_MAX_STEPS, MODULO, CoreVM
from .ir import Register

BRANCH_OPCODES = ("brz", "brnz")
PATHS = ("taken", "not_taken")


# {"責務": "Core v1の実行ケース（category=execution、profile=core）か判定する", "処理": ["categoryとprofile.nameを見る"], "引数": ["case: ConformanceCase"], "戻り値": ["対象ならTrue"], "副作用": [], "エラー": []}
def _is_core_execution(case) -> bool:
    return (
        case.data.get("category") == "execution"
        and case.data.get("profile", {}).get("name") == "core"
    )


# {"責務": "分岐命令の成否を、実行前のレジスタ値から決める", "処理": ["brzは値が0なら成立、brnzは値が0でなければ成立", "オペランドがレジスタなら現在値、即値なら値を使う"], "引数": ["vm: 実行前のCoreVM", "instruction: 分岐命令"], "戻り値": ["'taken'（分岐した）か'not_taken'（分岐しなかった）"], "副作用": [], "エラー": []}
def _decide(vm: CoreVM, instruction) -> str:
    operand = instruction.operands[0]
    if isinstance(operand, Register):
        value = vm.registers[operand.index]
    else:
        value = operand.value % MODULO
    taken = (value == 0) if instruction.opcode == "brz" else (value != 0)
    return "taken" if taken else "not_taken"


# {"責務": "1つのケースを実行し、分岐命令ごとに通った経路を集める", "処理": ["ケースのソースを解析する", "環境（メモリ・segment・上限・helper）をconformance実行と同じ設定でCoreVMに渡す", "停止・trap・上限まで1命令ずつ進め、分岐命令は実行前に成否を記録する"], "引数": ["case: ConformanceCase"], "戻り値": ["(Program, {命令位置: 通った経路の集合})"], "副作用": [], "エラー": ["ソースの構文違反はCoreSyntaxErrorをそのまま送出する"]}
def _observe_branches(case):
    program = CoreParser().parse(case.data["source"]["text"])
    outcomes: dict[int, set[str]] = {}
    if not program.instructions:
        return program, outcomes
    env = case.data.get("environment", {})
    vm = CoreVM(
        program,
        memory_bytes=env.get("memory_bytes", 4096),
        segments=env.get("memory_segments", []),
        max_steps=env.get("max_steps", DEFAULT_MAX_STEPS),
        helpers=env.get("helpers", []),
    )
    for _ in range(vm.max_steps):
        pc = vm.pc
        instruction = program.instructions[pc]
        decision = (
            _decide(vm, instruction) if instruction.opcode in BRANCH_OPCODES else None
        )
        try:
            halted = vm.step()
        except CoreTrap:
            break
        if decision is not None:
            outcomes.setdefault(pc, set()).add(decision)
        if halted:
            break
    return program, outcomes


# {"責務": "全ケースの実行結果から、分岐命令の両経路が通ったかを数える（分岐命令ごとに判定）", "処理": ["Core v1の実行ケースだけを対象にする", "各ケースの分岐命令を1つずつ、taken・not_takenの通過を見る", "通った経路の分岐命令数を数える", "通っていない経路を'ケース名:pc=位置 opcode 経路'で列挙する（未実行の分岐命令は両方が列挙される）"], "引数": ["cases: ConformanceCaseの列"], "戻り値": ["{taken: 分岐した経路が通った分岐命令の数, not_taken: 分岐しなかった経路が通った分岐命令の数, uncovered: 通っていない経路の文字列の一覧}"], "副作用": [], "エラー": ["ソースの構文違反はCoreSyntaxErrorをそのまま送出する"]}
def branch_coverage(cases) -> dict:
    taken = 0
    not_taken = 0
    uncovered: list[str] = []
    for case in cases:
        if not _is_core_execution(case):
            continue
        program, outcomes = _observe_branches(case)
        for pc, instruction in enumerate(program.instructions):
            if instruction.opcode not in BRANCH_OPCODES:
                continue
            seen = outcomes.get(pc, set())
            for path in PATHS:
                if path in seen:
                    if path == "taken":
                        taken += 1
                    else:
                        not_taken += 1
                else:
                    uncovered.append(
                        f"{case.data['id']}:pc={pc} {instruction.opcode} {path}"
                    )
    return {"taken": taken, "not_taken": not_taken, "uncovered": uncovered}


# {"責務": "分岐網羅の結果を、指定した形式の文字列にする", "処理": ["jsonなら指定順のキーでJSONにする", "textなら件数と未通過の一覧を行で出す"], "引数": ["report: branch_coverageの戻り値", "fmt: 'text'か'json'"], "戻り値": ["出力文字列（末尾に改行を含む）"], "副作用": [], "エラー": []}
def format_branch_coverage(report: dict, fmt: str = "text") -> str:
    if fmt == "json":
        return json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    lines = [
        f"taken: {report['taken']}",
        f"not_taken: {report['not_taken']}",
        f"uncovered: {len(report['uncovered'])}",
    ]
    lines.extend(f"  {item}" for item in report["uncovered"])
    return "\n".join(lines) + "\n"
