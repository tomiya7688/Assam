"""Core IRの差分（assam/core_ir_diff.py の ir_diff）のテスト。"""

from assam.core_ir_diff import ir_diff
from assam.core_parser import CoreParser


# {"責務": "Core v1 textをProgram(IR)にするテスト用ヘルパー", "処理": ["CoreParserで解析する"], "引数": ["source: Core v1 text"], "戻り値": ["Program"], "副作用": [], "エラー": ["構文違反はCoreSyntaxError"]}
def _ir(source):
    return CoreParser().parse(source)


def test_ir_diff_is_empty_for_same_program():
    program = _ir("    const r1, 1\n    halt\n")
    assert ir_diff(program, _ir("    const r1, 1\n    halt\n")) == ""


def test_ir_diff_shows_added_instruction():
    before = _ir("    const r1, 1\n    halt\n")
    after = _ir("    const r1, 1\n    const r2, 2\n    halt\n")
    difference = ir_diff(before, after)
    assert "+    const r2, 2" in difference
    removed = [
        line
        for line in difference.splitlines()
        if line.startswith("-") and not line.startswith("---")
    ]
    assert removed == []


def test_ir_diff_shows_changed_instruction():
    before = _ir("    const r1, 1\n    halt\n")
    after = _ir("    const r1, 2\n    halt\n")
    difference = ir_diff(before, after)
    assert "-    const r1, 1" in difference
    assert "+    const r1, 2" in difference
