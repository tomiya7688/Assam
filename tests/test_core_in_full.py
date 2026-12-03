"""Core v1のcanonical textをFullのtext parserがそのまま受理することのテスト(PRO-18)。"""

import pytest
from test_core_emitter import GOLDEN

from assam import CoreParser, parse_program


@pytest.mark.parametrize("source", GOLDEN.values(), ids=GOLDEN.keys())
def test_full_text_parser_accepts_canonical_core_text(source):
    core, full = CoreParser().parse(source), parse_program(source)
    assert full.labels == core.labels
    assert [i.operands for i in full.instructions] == [
        i.operands for i in core.instructions
    ]
    assert [i.source_line for i in full.instructions] == [
        i.source_line for i in core.instructions
    ]


def test_opcodes_keep_their_name_or_take_the_full_canonical_name():
    source = GOLDEN["every_instruction"]
    pairs = [
        (c.opcode, f.opcode)
        for c, f in zip(
            CoreParser().parse(source).instructions,
            parse_program(source).instructions,
            strict=True,
        )
    ]
    mapping = dict(pairs)
    # 同じopcodeが複数回現れても、対応するFull名は常に1つ
    assert len(set(pairs)) == len(mapping)
    renamed = {core: full for core, full in mapping.items() if core != full}
    assert renamed["mov"] == "Move" and renamed["shl"] == "ShiftLeft"
    assert all(core not in renamed for core in ("const", "mulhu", "beq", "hcall"))
