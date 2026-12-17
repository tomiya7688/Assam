"""ランタイムhelper(登録表・add_carry・copy_checked・CoreVMへの登録・conformanceのhelpers検査)の単体テスト。"""

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from assam.assembler import assemble
from assam.conformance_case import ConformanceCase
from assam.conformance_runner import ConformanceRunner
from assam.core_vm import CoreVM
from assam.runtime_helpers import (
    REGISTRY_PATH,
    load_registry,
    parse_registry,
    registry_entries,
)

M = 2**64
MAX = M - 1
ADD_CARRY = 0xFFFF0001
COPY_CHECKED = 0xFFFF0002
UNKNOWN = 0xFFFF0003
# コピー試験の初期内容: offset 16 に 0a0b0c0d、offset 1024 に 0x01を256byte(重ならない)
SEGMENTS = [
    {"offset": 1024, "hex": "01" * 256},
    {"offset": 16, "hex": "0a0b0c0d"},
]


# {"責務": "Core原文を読み、CoreVMを作って実行し、観測と実行前の状態を返す", "処理": ["assembleで原文を基底のProgramにする", "CoreVMを作る", "実行前のメモリを控える", "実行する"], "引数": ["text: Core原文", "env: CoreVMへ渡す追加引数"], "戻り値": ["(vm, 観測dict, 実行前のメモリbytes)"], "副作用": ["VMを実行する"], "エラー": ["不正な入力はValueError"]}
def run(text, **env):
    vm = CoreVM(assemble(text), **env)
    before = bytes(vm.memory.data)
    return vm, vm.run(), before


# {"責務": "観測のレジスタ値を整数で取り出す", "処理": ["文字列の10進を整数にする"], "引数": ["obs: 観測dict", "n: レジスタ番号"], "戻り値": ["整数"], "副作用": [], "エラー": []}
def reg(obs, n):
    return int(obs["registers"][n])


class RegistryTest(unittest.TestCase):
    # {"責務": "登録表が読めて、2つの番号と名前・版が登録内容どおりか確かめる", "処理": ["load_registryとregistry_entriesを呼ぶ", "番号集合と名前・版を比べる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_registry_loads_with_two_entries(self):
        entries = registry_entries()
        self.assertEqual(set(entries), {ADD_CARRY, COPY_CHECKED})
        self.assertEqual(entries[ADD_CARRY]["name"], "assam.test.add_carry")
        self.assertEqual(entries[COPY_CHECKED]["name"], "assam.test.copy_checked")
        for entry in entries.values():
            self.assertEqual(entry["version"], 1)
        self.assertEqual(load_registry(REGISTRY_PATH).keys(), entries.keys())


class AddCarryTest(unittest.TestCase):
    # {"責務": "add_carryをCoreVMで実行し、結果と他レジスタの不変を確かめる", "処理": ["r1=a, r2=b, r3〜r6に目印を置く", "hcallを実行する", "r0・r3〜r6を比べる"], "引数": ["a: 被加数", "b: 加数"], "戻り値": ["(r1, r2)"], "副作用": [], "エラー": []}
    def add(self, a, b):
        text = (
            f"const r1, {a}\nconst r2, {b}\n"
            "const r3, 33\nconst r4, 44\nconst r5, 55\nconst r6, 66\n"
            f"hcall {ADD_CARRY}\nhalt\n"
        )
        _, obs, _ = run(text, helpers=[ADD_CARRY])
        self.assertEqual(obs["status"], "halted")
        self.assertEqual(reg(obs, 0), 0)
        self.assertEqual([reg(obs, n) for n in (3, 4, 5, 6)], [33, 44, 55, 66])
        return reg(obs, 1), reg(obs, 2)

    # {"責務": "桁上がりありと無しの和を確かめる", "処理": ["MAX+1はr1=0・r2=1", "1+2はr1=3・r2=0"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_carry_and_plain_sum(self):
        self.assertEqual(self.add(MAX, 1), (0, 1))
        self.assertEqual(self.add(1, 2), (3, 0))

    # {"責務": "helpers省略時はhcallがunknown_helper trapになることを確かめる", "処理": ["helpersなしでCoreVMを作る", "hcallを実行する", "trapの内容を比べる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_default_helpers_trap_unknown_helper(self):
        _, obs, _ = run(f"hcall {ADD_CARRY}\nhalt\n")
        self.assertEqual(obs["status"], "trapped")
        self.assertEqual(
            obs["trap"], {"kind": "unknown_helper", "pc": 0, "id": ADD_CARRY}
        )

    # {"責務": "末尾の登録済みhcallがinvalid_jump_target trapになり、レジスタとメモリを変えないことを確かめる", "処理": ["r1・r2・r3に値を置き末尾にhcallを置く", "helperごとに実行する", "trapの内容とr1・r2・メモリが実行前の値のままか比べる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_last_instruction_hcall_traps_without_side_effects(self):
        for number in (ADD_CARRY, COPY_CHECKED):
            with self.subTest(helper=number):
                text = f"const r1, 100\nconst r2, 16\nconst r3, 4\nhcall {number}\n"
                vm, obs, before = run(
                    text,
                    memory_bytes=2048,
                    segments=SEGMENTS,
                    helpers=[ADD_CARRY, COPY_CHECKED],
                )
                self.assertEqual(obs["status"], "trapped")
                self.assertEqual(
                    obs["trap"],
                    {"kind": "invalid_jump_target", "pc": 3, "target": "4"},
                )
                self.assertEqual([reg(obs, 1), reg(obs, 2)], [100, 16])
                self.assertEqual(bytes(vm.memory.data), before)

    # {"責務": "登録されていれば実行でき、不正な登録は拒否されることを確かめる", "処理": ["登録ありで実行", "未知番号・重複・bool・範囲外をValueErrorにする"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_helpers_argument_validation(self):
        _, obs, _ = run(f"hcall {ADD_CARRY}\nhalt\n", helpers={ADD_CARRY})
        self.assertEqual(obs["status"], "halted")
        program = assemble("halt\n")
        for bad in ([UNKNOWN], [5], [ADD_CARRY, ADD_CARRY], [True], [2**32], [-1]):
            with self.subTest(helpers=bad), self.assertRaises(ValueError):
                CoreVM(program, helpers=bad)


class CopyCheckedTest(unittest.TestCase):
    # {"責務": "copy_checkedをCoreVMで実行し、観測と実行前のメモリを返す", "処理": ["r1=dst, r2=src, r3=lenを置く", "hcallを実行する", "観測と実行前のメモリを返す"], "引数": ["dst・src・length: 引数", "memory_bytes: メモリ量"], "戻り値": ["(vm, 観測dict, 実行前のメモリbytes)"], "副作用": ["VMを実行する"], "エラー": []}
    def call(self, dst, src, length, memory_bytes=2048):
        text = (
            f"const r1, {dst}\nconst r2, {src}\nconst r3, {length}\n"
            f"hcall {COPY_CHECKED}\nhalt\n"
        )
        vm, obs, before = run(
            text, memory_bytes=memory_bytes, segments=SEGMENTS, helpers=[COPY_CHECKED]
        )
        self.assertEqual(obs["status"], "halted")
        return vm, obs, before

    # {"責務": "失敗時にstatusを返し、r2=0、メモリ不変であることを確かめる", "処理": ["呼び出す", "r1=status・r2=0を比べる", "メモリが実行前と同じか比べる"], "引数": ["status: 期待するstatus", "dst・src・length: 引数"], "戻り値": [], "副作用": [], "エラー": []}
    def assert_failed(self, status, dst, src, length, memory_bytes=2048):
        vm, obs, before = self.call(dst, src, length, memory_bytes)
        self.assertEqual(reg(obs, 1), status)
        self.assertEqual(reg(obs, 2), 0)
        self.assertEqual(bytes(vm.memory.data), before)

    # {"責務": "成功時にdstだけが変わり、r2=lenになることを確かめる", "処理": ["呼び出す", "r1=0・r2=lenを比べる", "dst外が不変、dstがsrc内容と一致するか比べる"], "引数": ["dst・src・length: 引数", "memory_bytes: メモリ量"], "戻り値": [], "副作用": [], "エラー": []}
    def assert_copied(self, dst, src, length, memory_bytes=2048):
        vm, obs, before = self.call(dst, src, length, memory_bytes)
        self.assertEqual(reg(obs, 1), 0)
        self.assertEqual(reg(obs, 2), length)
        after = bytes(vm.memory.data)
        self.assertEqual(
            after[:dst] + after[dst + length :], before[:dst] + before[dst + length :]
        )
        self.assertEqual(after[dst : dst + length], before[src : src + length])

    # {"責務": "通常のコピーが成功し、変化がdstに限られることを確かめる", "処理": ["3byteをoffset 16から100へコピーする", "成功とメモリの差分を比べる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_success_copy_changes_only_destination(self):
        self.assert_copied(dst=100, src=16, length=3)

    # {"責務": "長さ0では範囲外の番地でも成功し、メモリが変わらないことを確かめる", "処理": ["src・dstを範囲外にして長さ0で呼ぶ", "status 0・r2=0・メモリ不変を比べる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_zero_length_out_of_range_succeeds_without_write(self):
        vm, obs, before = self.call(dst=5000, src=5000, length=0)
        self.assertEqual(reg(obs, 1), 0)
        self.assertEqual(reg(obs, 2), 0)
        self.assertEqual(bytes(vm.memory.data), before)

    # {"責務": "上限の256byteは成功することを確かめる", "処理": ["src=1024・dst=1536・len=256で呼ぶ", "成功と差分を比べる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_length_256_succeeds(self):
        self.assert_copied(dst=1536, src=1024, length=256)

    # {"責務": "257byteは長さ超過(status 1)になり、メモリが変わらないことを確かめる", "処理": ["len=257で呼ぶ", "status 1を確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_length_257_is_too_long(self):
        self.assert_failed(1, dst=1536, src=1024, length=257)

    # {"責務": "srcが範囲外ならstatus 2になることを確かめる", "処理": ["src=2044・len=8で呼ぶ", "status 2を確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_source_out_of_range(self):
        self.assert_failed(2, dst=0, src=2044, length=8)

    # {"責務": "srcの折返しをstatus 2として拒否することを確かめる", "処理": ["src=2^64-1・len=2で呼ぶ", "status 2を確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_source_wraparound_is_out_of_range(self):
        self.assert_failed(2, dst=0, src=MAX, length=2)

    # {"責務": "dstが範囲外ならstatus 2になることを確かめる", "処理": ["dst=2044・len=8で呼ぶ", "status 2を確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_destination_out_of_range(self):
        self.assert_failed(2, dst=2044, src=0, length=8)

    # {"責務": "重なりがstatus 3になり、メモリが変わらないことを確かめる", "処理": ["src=16・dst=17・len=4で呼ぶ", "status 3を確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_overlap_is_rejected(self):
        self.assert_failed(3, dst=17, src=16, length=4)

    # {"責務": "隣接(dst=src+len)は重なりではなく成功することを確かめる", "処理": ["src=16・dst=20・len=4で呼ぶ", "成功と差分を比べる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_adjacent_copy_succeeds(self):
        self.assert_copied(dst=20, src=16, length=4)


class RegistryParseTest(unittest.TestCase):
    # {"責務": "必須キーの欠けた登録表を拒否することを確かめる", "処理": ["登録表のJSONを読み、深いコピーのstatus_noteを消す", "parse_registryがValueErrorになるか確かめる"], "引数": [], "戻り値": [], "副作用": ["ファイルを読む"], "エラー": []}
    def test_missing_key_is_rejected(self):
        data = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        broken = copy.deepcopy(data)
        del broken["helpers"][0]["status_note"]
        with self.assertRaises(ValueError):
            parse_registry(broken)
        parse_registry(data)  # 元の内容は有効

    # {"責務": "clobberにr3がある登録表を拒否することを確かめる", "処理": ["深いコピーのclobberをr3にする", "parse_registryがValueErrorになるか確かめる"], "引数": [], "戻り値": [], "副作用": ["ファイルを読む"], "エラー": []}
    def test_clobber_outside_r1_r2_is_rejected(self):
        data = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        broken = copy.deepcopy(data)
        broken["helpers"][0]["clobber"] = ["r3"]
        with self.assertRaises(ValueError):
            parse_registry(broken)

    # {"責務": "clobberに文字列以外の要素がある登録表がTypeErrorでなくValueErrorになることを確かめる", "処理": ["clobberを[{}]・[[]]にした深いコピーを作る", "parse_registryがValueErrorになるか確かめる", "r1・r2は受理されることも確かめる"], "引数": [], "戻り値": [], "副作用": ["ファイルを読む"], "エラー": []}
    def test_clobber_non_string_elements_raise_value_error(self):
        data = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        for bad in ([{}], [[]], [1], [None]):
            broken = copy.deepcopy(data)
            broken["helpers"][0]["clobber"] = bad
            with self.subTest(clobber=bad), self.assertRaises(ValueError):
                parse_registry(broken)
        ok = copy.deepcopy(data)
        ok["helpers"][0]["clobber"] = ["r1", "r2"]
        parse_registry(ok)


class ConformanceHelpersCaseTest(unittest.TestCase):
    # {"責務": "environment.helpersを持つケースを一時ファイルに書いて読み込む", "処理": ["ケースdictを作る", "changesで項目を差し替える", "一時ディレクトリへJSONで書く", "ConformanceCase.loadで読む"], "引数": ["helpers: environmentに書く値", "changes: ケースdictの差し替え項目(category・profile・expectなど)"], "戻り値": ["ConformanceCase"], "副作用": ["一時ファイルを書く"], "エラー": ["構造不正はValueError"]}
    def load(self, helpers, **changes):
        case = {
            "schema_version": 1,
            "id": "test.helpers",
            "category": "execution",
            "profile": {"name": "core"},
            "source": {"text": f"hcall {ADD_CARRY}\nhalt\n"},
            "environment": {"helpers": helpers},
            "expect": {"status": "halted"},
        }
        case.update(changes)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "case.json")
            path.write_text(json.dumps(case), encoding="utf-8")
            return ConformanceCase.load(path)

    # {"責務": "H2でCore実行ケースのenvironment.helpersが読込めることを確かめる", "処理": ["[ADD_CARRY]と[]のケースをloadする", "ValueErrorにならないことを確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_environment_helpers_accepted_for_core_execution(self):
        self.assertEqual(
            self.load([ADD_CARRY]).data["environment"]["helpers"], [ADD_CARRY]
        )
        self.assertEqual(self.load([]).data["environment"]["helpers"], [])

    # {"責務": "full・parseのケースにenvironment.helpersがあれば読込時に拒否されることを確かめる", "処理": ["profile full・category parseのケースをそれぞれloadする", "ValueErrorになるか確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_environment_helpers_rejected_for_full_and_parse(self):
        with self.assertRaises(ValueError):
            self.load([ADD_CARRY], profile={"name": "full"})
        with self.assertRaises(ValueError):
            self.load(
                [ADD_CARRY],
                category="parse",
                expect={"accepted": True, "canonical": "halt\n"},
            )

    # {"責務": "公開スキーマがenvironment.helpersを受理し、禁止の組み合わせと不正値を拒否することを確かめる(ローダーとスキーマの一致)", "処理": ["helpersなし・[ADD_CARRY]のケースは検証エラーなしを確かめる", "重複・文字列・範囲外は検証エラーを確かめる", "parse・fullのhelpers付きは検証エラーを確かめる"], "引数": [], "戻り値": [], "副作用": ["スキーマファイルを読む"], "エラー": []}
    def test_published_schema_accepts_environment_helpers(self):
        import jsonschema

        schema_path = (
            Path(__file__).resolve().parent.parent
            / "assam"
            / "data"
            / "conformance-case-v1.schema.json"
        )
        validator = jsonschema.Draft202012Validator(
            json.loads(schema_path.read_text(encoding="utf-8"))
        )
        case = {
            "schema_version": 1,
            "id": "test.helpers",
            "category": "execution",
            "profile": {"name": "core"},
            "source": {"text": "halt\n"},
            "environment": {},
            "expect": {"status": "halted"},
        }
        self.assertEqual(list(validator.iter_errors(case)), [])
        case["environment"] = {"helpers": [ADD_CARRY]}
        self.assertEqual(list(validator.iter_errors(case)), [])
        for bad in ([ADD_CARRY, ADD_CARRY], ["x"], [2**32]):
            with self.subTest(helpers=bad):
                case["environment"] = {"helpers": bad}
                self.assertNotEqual(list(validator.iter_errors(case)), [])
        parse_case = {
            "schema_version": 1,
            "id": "test.helpers.parse",
            "category": "parse",
            "profile": {"name": "core"},
            "source": {"text": "halt\n"},
            "environment": {"helpers": [ADD_CARRY]},
            "expect": {"accepted": True, "canonical": "halt\n"},
        }
        self.assertNotEqual(list(validator.iter_errors(parse_case)), [])
        full_case = dict(
            case, profile={"name": "full"}, environment={"helpers": [ADD_CARRY]}
        )
        self.assertNotEqual(list(validator.iter_errors(full_case)), [])

    # {"責務": "重複・文字列・bool・範囲外のhelpersを読込時に拒否することを確かめる", "処理": ["不正な値ごとにloadを呼ぶ", "ValueErrorになるか確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_invalid_helpers_are_rejected(self):
        for bad in ([ADD_CARRY, ADD_CARRY], ["x"], [True], [2**32], "x"):
            with self.subTest(helpers=bad), self.assertRaises(ValueError):
                self.load(bad)


# {"責務": "conformanceのhelpers対応(外部実装では除外、Python参照ではCoreVMへ渡す)を確かめる", "処理": ["一時ケースを読む", "外部実装のsubprocessを差し替えて除外と件数を確かめる", "Python参照でhelperが効くことを確かめる"], "引数": [], "戻り値": [], "副作用": ["一時ファイルを書く"], "エラー": []}
class ConformanceRunnerHelpersTest(unittest.TestCase):
    # {"責務": "ケースを一時ディレクトリへ書いて読み込む", "処理": ["JSONを書く", "ConformanceCase.loadで読む", "読んだ結果を返す(ディレクトリは呼出し側で使い終える)"], "引数": ["tmp: 一時ディレクトリ", "name: ファイル名", "case: ケースdict"], "戻り値": ["ConformanceCase"], "副作用": ["ファイルを書く"], "エラー": ["構造不正はValueError"]}
    def write_case(self, tmp, name, case):
        path = Path(tmp, name)
        path.write_text(json.dumps(case), encoding="utf-8")
        return ConformanceCase.load(path)

    # {"責務": "helpers付きとの対比で使う通常のCore実行ケースを作る", "処理": ["source・expect・environmentを組む"], "引数": ["source: Core原文", "environment: environmentのdict"], "戻り値": ["ケースdict"], "副作用": [], "エラー": []}
    def core_case(self, source, environment, expect):
        return {
            "schema_version": 1,
            "id": f"test.{len(source)}.{len(json.dumps(environment))}",
            "category": "execution",
            "profile": {"name": "core"},
            "source": {"text": source},
            "environment": environment,
            "expect": expect,
        }

    # {"責務": "helpers非対応の外部実装では、helpers付きケースを実行せず除外して報告することを確かめる", "処理": ["subprocess.runを差し替えて成功のJSONを返す", "helpers付きと通常のケースを渡す", "skipped・total・外部起動回数を確かめる", "helpers付きだけなら拒否されることを確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_external_impl_skips_helpers_cases(self):
        helpers_case = self.core_case(
            f"hcall {ADD_CARRY}\nhalt\n",
            {"helpers": [ADD_CARRY]},
            {"status": "halted"},
        )
        plain_case = self.core_case("halt\n", {}, {"status": "halted"})
        fake = mock.Mock(returncode=0, stdout=b'{"status": "halted"}')
        with tempfile.TemporaryDirectory() as tmp:
            helpers_loaded = self.write_case(tmp, "helpers.json", helpers_case)
            plain_loaded = self.write_case(tmp, "plain.json", plain_case)
            with mock.patch(
                "assam.conformance_runner.subprocess.run", return_value=fake
            ) as run_mock:
                report = ConformanceRunner(impl="does-not-matter").run_cases(
                    [helpers_loaded, plain_loaded]
                )
                self.assertEqual(report["skipped"], [helpers_loaded.id])
                self.assertEqual(report["total"], 1)
                self.assertEqual(report["passed"], 1)
                self.assertEqual(run_mock.call_count, 1)
                with self.assertRaises(ValueError):
                    ConformanceRunner(impl="does-not-matter").run_cases(
                        [helpers_loaded]
                    )
                self.assertEqual(run_mock.call_count, 1)
                # 対応を宣言すれば除外せずに実行する
                report = ConformanceRunner(
                    impl="does-not-matter", helpers_supported=True
                ).run_cases([helpers_loaded])
                self.assertEqual(report["skipped"], [])
                self.assertEqual(report["total"], 1)

    # {"責務": "Python参照runnerがhelpersをCoreVMへ渡し、登録済みhcallが実行されることを確かめる", "処理": ["helpers付きのhcallケースを作る", "run_caseで観測する", "helpersなしの同じケースはtrapすることを確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_python_runner_passes_helpers_to_core_vm(self):
        number = 4294901761  # 0xFFFF0001 (ADD_CARRY と同じ番号)
        source = f"hcall {number}\nhalt\n"
        with tempfile.TemporaryDirectory() as tmp:
            with_helpers = self.write_case(
                tmp,
                "with.json",
                self.core_case(source, {"helpers": [number]}, {"status": "halted"}),
            )
            without = self.write_case(
                tmp,
                "without.json",
                self.core_case(source, {}, {"status": "trapped"}),
            )
            runner = ConformanceRunner(impl=None)
            result = runner.run_case(with_helpers)
            self.assertEqual(result["actual"]["status"], "halted")
            self.assertEqual(runner.run_case(without)["status"], "passed")

    # {"責務": "Python参照runnerの報告がhelpers付きケースを実行し、skippedが空であることを確かめる", "処理": ["helpers付きケースだけでrun_casesを呼ぶ", "total・skipped・結果の実際のstatusを確かめる"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def test_python_report_runs_helpers_case(self):
        case = self.core_case(
            f"hcall {ADD_CARRY}\nhalt\n",
            {"helpers": [ADD_CARRY]},
            {"status": "halted"},
        )
        with tempfile.TemporaryDirectory() as tmp:
            loaded = self.write_case(tmp, "case.json", case)
            report = ConformanceRunner(impl=None).run_cases([loaded])
        self.assertEqual(report["total"], 1)
        self.assertEqual(report["skipped"], [])
        self.assertIn(report["results"][0]["status"], ("passed", "failed"))
        self.assertEqual(report["results"][0]["actual"]["status"], "halted")


if __name__ == "__main__":
    unittest.main()
