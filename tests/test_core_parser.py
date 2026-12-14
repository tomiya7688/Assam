"""Core v1 canonical text parserの受理・拒否と診断コードのテスト。"""

import pytest

from assam import CoreParser, CoreSyntaxError, InstructionSet
from assam.ir import Immediate, Register, Symbol
from assam.profile import ProgramProfile

# 診断コードごとの負例: (source, 期待する行, 期待する列)
NEGATIVE_CASES = {
    "core.syntax.unknown_opcode": [
        ("Halt", 1, 1),
        ("move r1, r2", 1, 1),
        ("    push r1", 1, 5),
        ("# comment", 1, 1),
    ],
    "core.syntax.operand_count": [
        ("halt r1", 1, 1),
        ("add r1, r2", 1, 1),
        ("halt halt", 1, 1),
    ],
    "core.syntax.operand_kind": [
        ("add r1, r2, 3", 1, 13),
        ("const r1, r2", 1, 11),
        ("const r1, +5", 1, 11),
        ("const r1, 0X10", 1, 11),
        ("const r1, 0x", 1, 11),
        ("const r05, 1", 1, 7),
        ("jr 0", 1, 4),
        ("jal r1, 0", 1, 9),
    ],
    "core.syntax.separator": [
        ("add r1 r2 r3", 1, 5),
        ("add r1,, r2, r3", 1, 8),
        ("add r1, r2, r3,", 1, 15),
        ("add , r1, r2, r3", 1, 5),
        ("halt,", 1, 5),
    ],
    "core.syntax.register_range": [
        ("add r32, r0, r0", 1, 5),
        ("add r0, r100, r0", 1, 9),
        ("jr r99", 1, 4),
        ("const r1, r99", 1, 11),
        ("add r0, r" + "9" * 6000 + ", r0", 1, 9),
    ],
    "core.syntax.immediate_range": [
        ("const r1, 18446744073709551616", 1, 11),
        ("const r1, -9223372036854775809", 1, 11),
        ("const r1, 0x00000000000000001", 1, 11),
        ("const r1, " + "9" * 6000, 1, 11),
        ("ld8u r1, r2, 2147483648", 1, 14),
        ("st8 r1, r2, -2147483649", 1, 13),
        ("trap 4294967296", 1, 6),
        ("trap -1", 1, 6),
        ("hcall 4294967296", 1, 7),
    ],
    "core.syntax.label_duplicate": [("a:\n    halt\na:\n    halt", 3, 1)],
    "core.syntax.label_undefined": [
        ("    jal r1, nowhere\n    halt", 1, 13),
        ("jal r1, halt", 1, 9),
    ],
    "core.syntax.label_reserved": [
        ("halt:\n    halt", 1, 1),
        ("r0:\n    halt", 1, 1),
        ("r32:\n    halt", 1, 1),
    ],
    "core.syntax.line_form": [
        ("a: halt", 1, 1),
        ("a :\n    halt", 1, 1),
        (":\n    halt", 1, 1),
        ("1a:\n    halt", 1, 1),
        ("    halt\nend:", 2, 1),
    ],
    "core.syntax.encoding": [
        (b"\xef\xbb\xbfhalt\n", 1, 1),
        ("﻿halt\n", 1, 1),
        (b"halt\n\xff\n", 2, 1),
        (b"halt ; \xff\n", 1, 8),
        ("halt\r", 1, 5),
        ("halt\r\r\n", 1, 5),
        ("halt ; \x00", 1, 8),
        ("halt\x0c", 1, 5),
        ("halt ; \x85", 1, 8),
        ("halt é", 1, 6),
    ],
    "core.profile.disallowed": [
        ('const r1, "5"', 1, 11),
        ('jal r1, "a;b"', 1, 9),
    ],
}


# {"責務": "拒否されるsourceの診断を取り出す", "処理": ["parseがCoreSyntaxErrorを送出することを確かめる"], "引数": ["source: strまたはbytes"], "戻り値": ["診断のtuple"]}
def diagnostics_of(source):
    with pytest.raises(CoreSyntaxError) as caught:
        CoreParser().parse(source)
    return caught.value.diagnostics


@pytest.mark.parametrize(
    "code,source,line,column",
    [(code, *case) for code, cases in NEGATIVE_CASES.items() for case in cases],
)
def test_negative_case(code, source, line, column):
    first = diagnostics_of(source)[0]
    assert (first.code, first.line, first.column) == (code, line, column)


def test_every_diagnostic_code_has_a_negative_case():
    assert set(NEGATIVE_CASES) == set(CoreParser.DIAGNOSTIC_CODES)


def test_diagnostic_output_shape_keeps_the_source_line():
    first = diagnostics_of("    halt\n    nope r1 ; why\r\n")[0]
    assert first.to_dict() == {
        "code": "core.syntax.unknown_opcode",
        "message": first.message,
        "line": 2,
        "column": 5,
        "source_line": "    nope r1 ; why",
    }
    assert first.message


def test_diagnostics_are_collected_in_source_order():
    source = "jal r1, missing\nnope\nadd r1\n"
    assert [(d.line, d.code) for d in diagnostics_of(source)] == [
        (1, "core.syntax.label_undefined"),
        (2, "core.syntax.unknown_opcode"),
        (3, "core.syntax.operand_count"),
    ]


def test_diagnostics_are_capped():
    assert len(diagnostics_of("nope\n" * 30)) == 20
    with pytest.raises(CoreSyntaxError) as caught:
        CoreParser(max_diagnostics=3).parse("nope\n" * 30)
    assert len(caught.value.diagnostics) == 3
    with pytest.raises(ValueError):
        CoreParser(max_diagnostics=0)


def test_broken_line_after_a_label_does_not_also_report_a_trailing_label():
    assert [d.code for d in diagnostics_of("a:\n    nope\n")] == [
        "core.syntax.unknown_opcode"
    ]


def test_operands_are_typed_by_the_registry():
    program = CoreParser().parse(
        "top:\n\tconst r31,0xFFFFFFFFFFFFFFFF ; comment é\r\n"
        "  ld8u r1 , r2 , -2147483648\n"
        "  brnz r1,end\n"
        "end:\n"
        "  trap 4294967295\n"
    )
    assert [i.opcode for i in program.instructions] == ["const", "ld8u", "brnz", "trap"]
    assert program.instructions[0].operands == (Register(31), Immediate(2**64 - 1))
    assert program.instructions[1].operands[2] == Immediate(-(2**31))
    assert program.instructions[2].operands[1] == Symbol("end")
    assert program.instructions[2].source_line == 4
    assert program.labels == {"top": 0, "end": 3}
    assert program.profile == InstructionSet.core_v1_profile_marker()


def test_lenient_forms_that_the_grammar_allows():
    program = CoreParser().parse(b"r05:\nconst r1, -0x10\nconst r2, 007\nconst r3, -0")
    assert [i.operands[1].value for i in program.instructions] == [-16, 7, 0]
    assert program.labels == {"r05": 0}


@pytest.mark.parametrize("source", ["", "\n", "; only a comment\r\n"])
def test_source_without_instructions_is_an_empty_program(source):
    program = CoreParser().parse(source)
    assert program.instructions == [] and program.labels == {}


def test_registry_defines_a_range_for_every_immediate_operand():
    for mnemonic, definition in InstructionSet().core_v1_definitions().items():
        for operand in definition["operands"]:
            if operand["kind"] not in {"register", "symbol"}:
                assert {"min", "max"} <= set(operand), mnemonic


# {"責務": "v1の印がDraftの印と異なり、Fullとして実行されないことを検査する", "処理": ["印を比較する", "検査が拒否することを確認する"], "引数": [], "戻り値": [], "副作用": [], "エラー": ["不一致はAssertionError"]}
def test_v1_marker_is_distinct_from_draft_and_not_run_as_draft():
    program = CoreParser().parse("halt\n")
    assert program.profile.to_dict() == {
        "name": "Assam Core",
        "version": "1",
        "registry_schema_version": 3,
    }
    assert program.profile != ProgramProfile("Assam Core", "draft", 2)
    for requested in (None, "core", "full"):
        with pytest.raises(ValueError, match="unsupported or incompatible"):
            InstructionSet().validate(program, profile=requested)
