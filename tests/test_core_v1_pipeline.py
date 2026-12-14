"""Core v1の変換・解析の経路(WP-B6): C frontend出力、analyzer、Draft印の拒否。"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from assam.analyzer import ProgramAnalyzer
from assam.c_frontend import CTranslator
from assam.core_parser import CoreParser
from assam.core_vm import CoreVM
from assam.instruction_set import InstructionSet
from assam.ir import Program
from assam.profile import ProgramProfile
from assam.vm import VM


class CoreV1PipelineTest(unittest.TestCase):
    def test_sum_example_translates_and_returns_42(self):
        program = CTranslator().translate(
            (ROOT / "examples/sum.c").read_text(encoding="utf-8")
        )
        self.assertEqual(program.profile, InstructionSet.core_v1_profile_marker())
        self.assertEqual(CoreVM(program).run()["registers"][1], "42")

    def test_shipped_core_v1_example_runs_to_42(self):
        text = (ROOT / "examples/sum.core-v1.assam").read_text(encoding="utf-8")
        self.assertEqual(CoreVM(CoreParser().parse(text)).run()["registers"][1], "42")

    def test_c_output_uses_only_core_v1_opcodes(self):
        program = CTranslator().translate(
            (ROOT / "examples/sum.c").read_text(encoding="utf-8")
        )
        allowed = set(InstructionSet().core_v1_definitions())
        self.assertLessEqual({i.opcode for i in program.instructions}, allowed)

    def test_analyzer_reports_v1_program(self):
        text = (ROOT / "examples/sum.core-v1.assam").read_text(encoding="utf-8")
        program = CoreParser().parse(text)
        report = ProgramAnalyzer().analyze(program, profile="core-v1")
        self.assertEqual(report["profile"], "core-v1")
        self.assertEqual(report["instruction_count"], 6)
        self.assertEqual(report["unreachable_instructions"], [])

    def test_analyzer_follows_v1_branches_conservatively(self):
        # brz は条件分岐として扱うので、次の命令も到達可能とする(静的には両方の経路が残る)
        text = "brz r1, end\nconst r1, 1\nend:\nhalt\n"
        report = ProgramAnalyzer().analyze(CoreParser().parse(text), profile="core-v1")
        self.assertEqual(report["unreachable_instructions"], [])

    def test_analyzer_v1_link_target_is_operand_one(self):
        text = "jal r31, f\nhalt\nf:\njr r31\n"
        report = ProgramAnalyzer().analyze(CoreParser().parse(text), profile="core-v1")
        self.assertEqual(report["unreachable_instructions"], [])

    # {"責務": "Draft印のIRと要求coreが拒否されることを検査する", "処理": ["解析と実行を試みる"], "引数": [], "戻り値": [], "副作用": [], "エラー": ["不一致はAssertionError"]}
    def test_draft_marked_ir_and_core_request_are_rejected(self):
        draft = ProgramProfile("Assam Core", "draft", 2)
        with self.assertRaisesRegex(ValueError, "draft profile has been removed"):
            ProgramAnalyzer().analyze(Program([], {}, draft))
        with self.assertRaisesRegex(ValueError, "draft profile has been removed"):
            VM(Program([], {}, draft))
        with self.assertRaisesRegex(ValueError, "draft profile has been removed"):
            ProgramAnalyzer().analyze(Program([], {}), profile="core")

    def test_v1_marker_must_match_requested_profile(self):
        program = Program([], {}, InstructionSet.core_v1_profile_marker())
        with self.assertRaisesRegex(ValueError, "unsupported or incompatible"):
            InstructionSet().resolve_profile(program, "full")


if __name__ == "__main__":
    unittest.main()
