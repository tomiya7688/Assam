"""Core v1 canonical emitterのgolden往復と正規化のテスト。"""

import json
from pathlib import Path

import pytest

from assam import CoreEmitter, CoreParser, CoreSyntaxError, InstructionSet
from assam.ir import Immediate, Instruction, Program, Register, StringLiteral, Symbol
from assam.profile import ProgramProfile

GOLDEN = {
    "countdown": (
        "entry:\n    const r1, 7\n    const r2, 1\n"
        "loop:\n    brz r1, done\n    add r1, r1, r2\n    jal r31, loop\n"
        "done:\n    halt\n"
    ),
    "limits": (
        "    const r0, 18446744073709551615\n"
        "    const r31, -9223372036854775808\n"
        "    ld8u r1, r2, -2147483648\n"
        "    st64 r1, r2, 2147483647\n"
        "    hcall 4294967295\n"
        "    trap 0\n"
    ),
    "two_labels": "a:\nb:\n    jal r31, a\n    jr r31\n    jal r30, b\n",
    "empty": "",
}


# {"責務": "registryのoperand定義に合う見本を作る", "処理": ["種別ごとに固定の表記を選ぶ"], "引数": ["operand: registryのoperand定義"], "戻り値": ["operandの文字列"]}
def sample_operand(operand):
    if operand["kind"] == "register":
        return "r3"
    if operand["kind"] == "symbol":
        return "start"
    return operand["max"]


# {"責務": "Core v1の全命令を1回ずつ含むcanonical textを作る", "処理": ["registryの定義順に命令行を並べる"], "引数": [], "戻り値": ["canonical text"]}
def all_instructions_source():
    lines = ["start:"]
    for mnemonic, definition in InstructionSet().core_v1_definitions().items():
        operands = ", ".join(sample_operand(o) for o in definition["operands"])
        lines.append(f"    {mnemonic} {operands}".rstrip())
    return "\n".join(lines) + "\n"


GOLDEN["every_instruction"] = all_instructions_source()


# {"責務": "比較用にProgramの内容を取り出す", "処理": ["source_lineを含まない辞書にする"], "引数": ["program: Program"], "戻り値": ["(命令の辞書一覧, labels)"]}
def shape(program):
    return [i.to_dict() for i in program.instructions], program.labels


@pytest.mark.parametrize("source", GOLDEN.values(), ids=GOLDEN.keys())
def test_canonical_text_round_trips(source):
    program = CoreParser().parse(source)
    assert CoreEmitter().emit(program) == source
    assert shape(CoreParser().parse(CoreEmitter().emit(program))) == shape(program)


def test_every_instruction_sample_covers_the_registry():
    program = CoreParser().parse(GOLDEN["every_instruction"])
    assert {i.opcode for i in program.instructions} == set(
        InstructionSet().core_v1_definitions()
    )
    assert len(program.instructions) == len(InstructionSet().core_v1_definitions())


@pytest.mark.parametrize("source", GOLDEN.values(), ids=GOLDEN.keys())
def test_program_survives_json(source):
    program = CoreParser().parse(source)
    loaded = Program.from_json(program.to_json())
    assert loaded.profile == program.profile
    assert CoreEmitter().emit(loaded) == source


@pytest.mark.parametrize(
    "source,canonical",
    [
        ("const r1,0x2A", "    const r1, 42\n"),
        ("\tconst  r1 ,\t-0x10  ; c\r\n", "    const r1, -16\n"),
        ("\n\n  halt\n\n", "    halt\n"),
        ("; header\n  a:  ; c\n halt", "a:\n    halt\n"),
        ("const r1, -0\nconst r2, 007\n", "    const r1, 0\n    const r2, 7\n"),
    ],
)
def test_non_canonical_input_is_normalized(source, canonical):
    emitted = CoreEmitter().emit(CoreParser().parse(source))
    assert emitted == canonical
    assert CoreEmitter().emit(CoreParser().parse(emitted)) == canonical


def test_program_without_a_marker_can_be_emitted():
    program = Program([Instruction("const", (Register(1), Immediate(5)))], {})
    assert CoreEmitter().emit(program) == "    const r1, 5\n"


# {"責務": "textで表せないProgramを出力しないことを検査する", "処理": ["不正なProgramを出力させ、拒否を確認する"], "引数": ["program: 不正なProgram"], "戻り値": [], "副作用": [], "エラー": ["拒否されなければ失敗"]}
@pytest.mark.parametrize(
    "program",
    [
        Program([Instruction("Halt")]),
        Program([Instruction("const", (Register(1), StringLiteral("5")))]),
        Program([Instruction("const", (Register(32), Immediate(0)))]),
        Program([Instruction("trap", (Immediate(-1),))]),
        Program([Instruction("jal", (Register(31), Symbol("nowhere")))]),
        Program([Instruction("halt ; hidden")]),
        Program([Instruction("halt\n    halt")]),
        Program([Instruction("halt")], {"a:\n    halt\nb": 0}),
        Program([Instruction("halt")], {"a ; x": 0}),
        Program([Instruction("halt")], {"end": 1}),
        Program([Instruction("halt")], {"far": 5}),
        Program([Instruction("halt")], {"neg": -1}),
        Program(
            [Instruction("halt")], profile=ProgramProfile("Assam Core", "draft", 2)
        ),
    ],
)
def test_emitter_never_writes_text_that_differs_from_the_program(program):
    with pytest.raises(ValueError):
        CoreEmitter().emit(program)


def test_emitter_reports_parser_diagnostics():
    with pytest.raises(CoreSyntaxError) as caught:
        CoreEmitter().emit(Program([Instruction("trap", (Immediate(-1),))]))
    assert caught.value.diagnostics[0].code == "core.syntax.immediate_range"


def test_ir_matches_the_shipped_schemas():
    jsonschema = pytest.importorskip("jsonschema")
    data = Path(__file__).resolve().parents[1] / "assam" / "data"

    def schema(name):
        return json.loads((data / name).read_text(encoding="utf-8"))

    value = CoreParser().parse(GOLDEN["every_instruction"]).to_dict()
    jsonschema.validate(value, schema("program-ir-v2.schema.json"))
    jsonschema.validate(value["profile"], schema("assam-core-profile-v1.schema.json"))
