"""IR(Program)から正規形のCore v1 textへの変換(disassemble)と、assembleとのラウンドトリップの検査。

小さなIRと examples の1件で、disassemble → assemble で同じIRに戻ることを確かめる。
"""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from assam.assembler import assemble  # noqa: E402
from assam.core_disasm import disassemble  # noqa: E402
from assam.ir import Program  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

SMALL_IR = {
    "schema_version": 2,
    "instructions": [
        {
            "opcode": "const",
            "operands": [
                {"kind": "register", "index": 1},
                {"kind": "immediate", "value": 17},
            ],
        },
        {
            "opcode": "add",
            "operands": [
                {"kind": "register", "index": 3},
                {"kind": "register", "index": 1},
                {"kind": "register", "index": 0},
            ],
        },
        {"opcode": "halt", "operands": []},
    ],
    "labels": {"start": 0},
}


def _ir_of(text: str) -> dict:
    # テキストを assemble して IR の dict にする(比較用)
    return _body(assemble(text).to_dict())


def _body(ir: dict) -> dict:
    # 命令列とlabelだけを比べる(profileは assemble が付ける版の印なので除く)
    return {"instructions": ir["instructions"], "labels": ir["labels"]}


class DisassembleRoundTripTest(unittest.TestCase):
    def test_small_ir_round_trips_to_same_ir(self):
        text = disassemble(SMALL_IR)
        self.assertEqual(_ir_of(text), _body(Program.from_dict(SMALL_IR).to_dict()))

    def test_small_ir_text_is_canonical(self):
        text = disassemble(json.dumps(SMALL_IR))
        self.assertEqual(
            text,
            "start:\n    const r1, 17\n    add r3, r1, r0\n    halt\n",
        )
        self.assertEqual(disassemble(SMALL_IR), text)

    def test_example_round_trips_to_same_ir(self):
        source = (ROOT / "examples" / "sum.core-v1.assam").read_text(encoding="utf-8")
        full_ir = assemble(source).to_dict()
        text = disassemble(full_ir)
        self.assertEqual(_ir_of(text), _body(full_ir))
        self.assertEqual(disassemble(json.dumps(full_ir)), text)

    def test_empty_program_gives_empty_text(self):
        self.assertEqual(disassemble({"schema_version": 2, "instructions": []}), "")

    def test_rejects_non_object_ir(self):
        with self.assertRaises(ValueError):
            disassemble([1, 2, 3])


if __name__ == "__main__":
    unittest.main()
