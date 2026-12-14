"""v1対応表のCIゲート(tools/check_target_tables.py)の検査。

出荷表がすべて合格すること、網羅に欠けた表と読めない表が不合格になること、
必須ターゲットの通常命令のunsupportedが不合格になり、abi_primitiveのunsupportedは合格することを確かめる。
"""

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from assam.instruction_set import InstructionSet

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "check_target_tables", ROOT / "tools" / "check_target_tables.py"
)
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)
X86 = ROOT / "examples/targets/x86-64-sysv-v1.mapping.json"
FPGA = ROOT / "examples/targets/custom-fpga-mini-v1.mapping.json"


# {"責務": "1つの対応表を書き換えて一時ファイルに置き、ゲートの検査結果を返す", "処理": ["JSONを読む", "mutateで書き換える", "一時ファイルへ書く", "gate.check_tableで検査する"], "引数": ["source: 元の表のパス", "mutate: 表のdictを書き換える関数"], "戻り値": ["(合否, 報告行)"], "副作用": ["一時ファイルを作って消す"], "エラー": []}
def _check_mutated(source, mutate):
    document = json.loads(source.read_text(encoding="utf-8"))
    mutate(document)
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / source.name
        path.write_text(json.dumps(document), encoding="utf-8")
        return gate.check_table(path)


# {"責務": "指定の命令の対応を、unsupportedだけの宣言に置き換える", "処理": ["target_mapping_idが一致する項目を探す", "variantsを1つのunsupported(理由つき)にする"], "引数": ["mapping_id: target_mapping_id", "reason: 理由文"], "戻り値": ["表のdictを書き換える関数"], "副作用": ["渡されたdictを書き換える"], "エラー": []}
def _unsupported(mapping_id, reason="test reason"):
    def mutate(document):
        for item in document["mappings"]:
            if item["target_mapping_id"] == mapping_id:
                item["variants"] = [{"when": {}, "unsupported": reason}]

    return mutate


# {"責務": "指定の命令の先頭に、条件が空(常に一致)のunsupported variantを足す", "処理": ["target_mapping_idが一致する項目を探す", "variantsの先頭に{when: {}, unsupported}を挿入する(既存variantは残す)"], "引数": ["mapping_id: target_mapping_id", "reason: 理由文"], "戻り値": ["表のdictを書き換える関数"], "副作用": ["渡されたdictを書き換える"], "エラー": []}
def _prepend_unsupported(mapping_id, reason="test reason"):
    def mutate(document):
        for item in document["mappings"]:
            if item["target_mapping_id"] == mapping_id:
                item["variants"] = [{"when": {}, "unsupported": reason}] + item[
                    "variants"
                ]

    return mutate


class CheckTargetTablesTest(unittest.TestCase):
    def test_every_shipped_v1_table_passes(self):
        self.assertGreaterEqual(len(gate.DEFAULT_TABLES), 4)
        for path in gate.DEFAULT_TABLES:
            with self.subTest(table=path.name):
                ok, line = gate.check_table(path)
                self.assertTrue(ok, line)
                self.assertTrue(line.startswith("ok "))

    def test_a_table_missing_a_core_mnemonic_fails_the_gate(self):
        # 通常opcodeを1つ欠くと、ゲートが失敗する(C3の受け入れ)
        document = json.loads(X86.read_text(encoding="utf-8"))
        document["mappings"] = [
            item
            for item in document["mappings"]
            if item["target_mapping_id"] != "assam.core.1.add"
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / X86.name
            path.write_text(json.dumps(document), encoding="utf-8")
            ok, line = gate.check_table(path)
        self.assertFalse(ok)
        self.assertIn("missing Core v1 mnemonics: add", line)

    def test_an_ordinary_instruction_unsupported_on_a_required_target_fails(self):
        # (a) 必須ターゲット(x86-64)の通常命令をunsupportedにすると不合格で、命令名が出る
        ok, line = _check_mutated(X86, _unsupported("assam.core.1.add"))
        self.assertFalse(ok)
        self.assertIn("unsupported on required target x86-64", line)
        self.assertIn("add", line)

    def test_an_abi_primitive_unsupported_on_a_required_target_passes(self):
        # (b) hcall(abi_primitive)はunsupportedでも宣言があれば合格
        ok, line = _check_mutated(X86, _unsupported("assam.core.1.hcall"))
        self.assertTrue(ok, line)
        self.assertTrue(line.startswith("ok "))

    def test_unsupported_on_a_non_required_target_passes(self):
        # (c) 必須でない表(custom-fpga-mini)はunsupportedが多くてもよく、既定の規則のまま合格
        ok, line = gate.check_table(FPGA)
        self.assertTrue(ok, line)
        ok, line = _check_mutated(FPGA, _unsupported("assam.core.1.add"))
        self.assertTrue(ok, line)

    def test_a_leading_unsupported_variant_on_a_required_target_fails(self):
        # (g) 先頭に空whenのunsupported variantを足しても、通常命令は必須ターゲットで不合格になる
        ok, line = _check_mutated(X86, _prepend_unsupported("assam.core.1.add"))
        self.assertFalse(ok)
        self.assertIn("unsupported on required target x86-64", line)
        self.assertIn("add", line)

    def test_a_leading_unsupported_variant_on_hcall_still_passes(self):
        # (h) hcall(abi_primitive)は先頭にunsupported variantを足しても合格する
        ok, line = _check_mutated(X86, _prepend_unsupported("assam.core.1.hcall"))
        self.assertTrue(ok, line)
        self.assertTrue(line.startswith("ok "))

    def test_a_leading_unsupported_variant_on_a_non_required_target_passes(self):
        # (i) 必須でない表(custom-fpga-mini)では、先頭にunsupported variantを足しても合格する
        ok, line = _check_mutated(FPGA, _prepend_unsupported("assam.core.1.add"))
        self.assertTrue(ok, line)

    def test_a_new_ordinary_opcode_without_a_table_entry_fails_main(self):
        # (d) 架空の通常命令を登録の命令集合に足し、x86表に宣言がなければ、ゲートは1を返す
        real = InstructionSet.core_v1_definitions

        def with_fake_opcode(self):
            definitions = real(self)
            definitions["zzfake"] = {
                "id": "core.zzfake",
                "mnemonic": "zzfake",
                "classification": "ordinary",
                "target_mapping_id": "assam.core.1.zzfake",
            }
            return definitions

        with mock.patch.object(InstructionSet, "core_v1_definitions", with_fake_opcode):
            self.assertEqual(gate.main(["check_target_tables.py", str(X86)]), 1)

    # {"責務": "既定の実行で必須ターゲットの表が欠けると1を返し、欠けた架空ターゲット名だけを報告することを確かめる", "処理": ["既定の表をx86-64だけに差し替える", "引数なしでmainを呼ぶ", "標準エラーの報告行を取得する", "欠けたターゲット名が含まれ、x86-64が含まれないことを確かめる"], "引数": [], "戻り値": ["[]"], "副作用": ["DEFAULT_TABLESを一時的に差し替える"], "エラー": []}
    def test_default_run_fails_when_a_required_target_table_is_missing(self):
        # (e) 既定の実行で必須ターゲットの表(aarch64・riscv64等)が無ければ1を返す
        # 欠落の報告は標準エラーに出るため、そこを取得して内容を確かめる
        with mock.patch.object(gate, "DEFAULT_TABLES", [X86]):
            stdout, stderr = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = gate.main(["check_target_tables.py"])
        self.assertEqual(code, 1)
        report = [
            line
            for line in stderr.getvalue().splitlines()
            if "required target tables missing" in line
        ]
        self.assertEqual(len(report), 1, stderr.getvalue())
        self.assertIn("aarch64", report[0])
        self.assertIn("riscv64", report[0])
        self.assertNotIn("x86-64", report[0])

    # {"責務": "出荷している既定の対応表すべてで、引数なしのmainが0を返すことを確かめる", "処理": ["実際のDEFAULT_TABLESをそのまま使う", "引数なしでmainを呼ぶ", "標準出力を捨てて終了コードを返す"], "引数": [], "戻り値": ["[]"], "副作用": ["標準出力と標準エラーへ報告を書く(取得して捨てる)"], "エラー": []}
    def test_default_run_over_shipped_tables_returns_zero(self):
        # (f) 実際の既定の表(必須ターゲットを含む)では引数なしの実行が合格する
        with (
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(gate.main(["check_target_tables.py"]), 0)

    def test_an_unreadable_table_fails_the_gate_without_raising(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "broken.mapping.json"
            path.write_text("{not json", encoding="utf-8")
            ok, line = gate.check_table(path)
        self.assertFalse(ok)
        self.assertTrue(line.startswith("FAIL broken.mapping.json"))

    def test_main_returns_one_when_any_table_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "broken.mapping.json"
            path.write_text("{}", encoding="utf-8")
            self.assertEqual(gate.main(["check_target_tables.py", str(path)]), 1)
        self.assertEqual(gate.main(["check_target_tables.py", str(X86)]), 0)


if __name__ == "__main__":
    unittest.main()
