"""IR の JSON round-trip で operand の種類と値が失われないことを確かめるテスト（Issue #10）。

register / numeric immediate / symbol / string literal の 4 種類を含むプログラムを
to_dict → json.dumps → json.loads → from_dict の順に通し、元と同じ種類・同じ値になることを見る。
"""

import json

from assam.ir import Immediate, Instruction, Program, Register, StringLiteral, Symbol


def _sample_program() -> Program:
    """4 種類の operand を含む短いプログラムを作る。

    JSON 化で種類が変わらないよう、各 operand は型の違う値を持たせる。

    引数:
        なし
    戻り値:
        Program: const（即値）、add（レジスタ）、brz（symbol）、文字列リテラルを含むプログラム
    """
    return Program(
        instructions=[
            Instruction("const", (Register(5), Immediate(-42))),
            Instruction("add", (Register(1), Register(2), Register(3))),
            Instruction("brz", (Register(5), Symbol("done"))),
            Instruction("print", (StringLiteral("r1"), StringLiteral("42"))),
        ],
        labels={"done": 3},
    )


def _roundtrip(program: Program) -> Program:
    """Program を JSON 文字列を経由して元に戻す。

    処理:
        to_dict → json.dumps → json.loads → from_dict を順に行う。

    引数:
        program (Program): 変換元のプログラム。
    戻り値:
        Program: JSON 経由で復元したプログラム。
    """
    text = json.dumps(program.to_dict(), ensure_ascii=False)
    return Program.from_dict(json.loads(text))


def test_operand_kinds_and_values_survive_json_roundtrip():
    """4 種類の operand が JSON round-trip 後も同じ型・同じ値で残ることを確かめる。

    処理:
        元のプログラムを round-trip し、各 operand の型（type）と値（dataclass 等価）を比べる。
    引数:
        なし
    戻り値:
        なし（assert で判定する）
    """
    original = _sample_program()
    restored = _roundtrip(original)

    assert restored.labels == original.labels
    assert len(restored.instructions) == len(original.instructions)
    for before, after in zip(original.instructions, restored.instructions):
        assert before.opcode == after.opcode
        assert len(before.operands) == len(after.operands)
        for lhs, rhs in zip(before.operands, after.operands):
            assert type(lhs) is type(rhs)
            assert lhs == rhs


def test_each_operand_kind_keeps_its_type_after_roundtrip():
    """種類ごとに復元後の型と値を個別に確かめる。

    処理:
        round-trip 後の各 operand について、Register / Immediate / Symbol / StringLiteral の
        型と、保持している値（index / value / name）を直接比べる。
    引数:
        なし
    戻り値:
        なし（assert で判定する）
    """
    restored = _roundtrip(_sample_program())
    const, add, brz, printed = restored.instructions

    assert type(const.operands[0]) is Register and const.operands[0].index == 5
    assert type(const.operands[1]) is Immediate and const.operands[1].value == -42
    assert type(add.operands[2]) is Register and add.operands[2].index == 3
    assert type(brz.operands[1]) is Symbol and brz.operands[1].name == "done"
    assert type(printed.operands[0]) is StringLiteral
    assert printed.operands[0].value == "r1"
    assert type(printed.operands[1]) is StringLiteral
    assert printed.operands[1].value == "42"


def test_string_literal_is_not_reinterpreted_as_register_or_number():
    """文字列リテラルの中身が register や数値に見えても、復元後も文字列のままであることを確かめる。

    処理:
        "r1" と "42" の StringLiteral を round-trip し、Register / Immediate に変わらないことを見る。
    引数:
        なし
    戻り値:
        なし（assert で判定する）
    """
    program = Program(instructions=[Instruction("print", (StringLiteral("r1"),))])
    restored = _roundtrip(program)
    operand = restored.instructions[0].operands[0]
    assert type(operand) is StringLiteral
    assert operand.value == "r1"
