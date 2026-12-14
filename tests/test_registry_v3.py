"""Registry schema v3: schema validation, consistency checks, and Full acceptance (WP-B3)."""

import copy
import json
import tempfile
import unittest
from pathlib import Path

import jsonschema

from assam.instruction_registry import load_registry
from assam.instruction_set import InstructionSet
from assam.ir import Instruction, Program

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "assam" / "data"
# PRO-28: Coreは基底の29命令。派生(mov・sub・beq・slt等)はアセンブラ層で基底の列に展開する
CORE_V1_MNEMONICS = {
    "const", "add", "mul", "mulhu", "mulhs", "divu", "divs", "and", "xor", "shl", "shr",
    "ld8u", "ld16u", "ld32u", "ld8s", "ld16s", "ld32s", "ld64", "st8", "st16", "st32", "st64",
    "brz", "brnz", "jal", "jr", "halt", "trap", "hcall",
}  # fmt: skip


def _read(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


class RegistrySchemaTests(unittest.TestCase):
    def setUp(self):
        self.schema = _read("instruction-registry-v3.schema.json")
        self.registry = _read("instruction_registry.json")
        self.validator = jsonschema.Draft202012Validator(self.schema)

    def test_schema_is_valid_and_bundled_registry_conforms(self):
        jsonschema.Draft202012Validator.check_schema(self.schema)
        self.assertEqual(list(self.validator.iter_errors(self.registry)), [])

    def test_schema_rejects_bad_entries(self):
        def mutated(change):
            registry = copy.deepcopy(self.registry)
            change(registry["instructions"][0])
            return registry

        bad = {
            "unknown trap": lambda e: e["traps"].append("nope"),
            "bad access": lambda e: e["operands"][0].update(access="rw"),
            "unknown field": lambda e: e.update(handler="x"),
            "core without width": lambda e: e.pop("width"),
            "range not decimal string": lambda e: e["operands"][0].update(min=1),
        }
        for label, change in bad.items():
            with self.subTest(label):
                self.assertTrue(
                    list(self.validator.iter_errors(mutated(change))), label
                )


class RegistryConsistencyTests(unittest.TestCase):
    def setUp(self):
        self.registry = _read("instruction_registry.json")
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def load(self, registry):
        path = Path(self.temp.name) / "registry.json"
        path.write_text(json.dumps(registry), encoding="utf-8")
        return load_registry(path)

    def entry(self, ident):
        return next(e for e in self.registry["instructions"] if e["id"] == ident)

    def test_core_v1_defines_every_instruction_including_mulh(self):
        _, _, core_v1, metadata = load_registry()
        self.assertEqual(set(core_v1), CORE_V1_MNEMONICS)
        self.assertEqual(len(core_v1), 29)
        self.assertEqual(metadata["schema_version"], 3)
        self.assertEqual(core_v1["mulhu"]["width"]["signedness"], "unsigned")
        self.assertEqual(core_v1["mulhs"]["width"]["signedness"], "signed")

    def test_core_v1_traps_and_classification(self):
        _, _, core_v1, _ = load_registry()
        for name in ("divu", "divs"):
            self.assertEqual(core_v1[name]["traps"], ["div_by_zero"])
        for name in ("ld8u", "ld64", "st8", "st64"):
            self.assertEqual(core_v1[name]["traps"], ["memory_out_of_range"])
        self.assertEqual(core_v1["jr"]["traps"], ["invalid_jump_target"])
        self.assertEqual(core_v1["hcall"]["classification"], "abi_primitive")
        ordinary = {n for n, e in core_v1.items() if e["classification"] == "ordinary"}
        self.assertEqual(ordinary, CORE_V1_MNEMONICS - {"hcall"})
        self.assertEqual(
            core_v1["ld16s"]["effects"]["memory"],
            {"read": True, "write": False, "width_bits": 16},
        )

    def test_handler_is_not_in_the_registry(self):
        for entry in self.registry["instructions"]:
            self.assertNotIn("handler", entry)
        self.assertIn("handler", InstructionSet().definition("Move"))

    def test_semantics_links_point_to_existing_documents(self):
        for entry in self.registry["instructions"]:
            if "semantics" in entry:
                self.assertTrue(
                    (ROOT / entry["semantics"].split("#")[0]).is_file(), entry["id"]
                )

    # {"責務": "矛盾したレジストリが拒否されることを検査する", "処理": ["項目を1つずつ壊して読み込む"], "引数": [], "戻り値": [], "副作用": ["一時ファイルを書く"], "エラー": ["拒否されなければAssertionError"]}
    def test_inconsistent_registries_are_rejected(self):
        def duplicate_id(r):
            r["instructions"].append(copy.deepcopy(r["instructions"][0]))

        def duplicate_mapping_id(r):
            self.entry("core.xor")["target_mapping_id"] = "assam.core.1.add"

        def unknown_trap(r):
            self.entry("core.add")["traps"] = ["overflow"]

        def full_name_collision(r):
            self.entry("core.add")["full_names"] = ["Move"]

        def full_names_collide_each_other(r):
            self.entry("core.add")["full_names"] = ["Plus"]
            self.entry("core.xor")["full_names"] = ["plus"]

        def alias_collision(r):
            self.entry("full.add")["aliases"] = ["mov"]

        def mapping_id_not_matching_mnemonic(r):
            self.entry("core.add")["target_mapping_id"] = "assam.core.1.plus"

        def full_only_with_mapping(r):
            self.entry("full.push")["target_mapping_id"] = "assam.core.1.push"

        def full_names_not_strings(r):
            self.entry("core.add")["full_names"] = [None]

        def bad_schema_version(r):
            r["schema_version"] = 2

        def missing_execution_entry(r):
            self.entry("full.push")["id"] = "full.pushx"

        # {"責務": "廃止したdraftのidを持つ不正レジストリを作る", "処理": ["idを置き換える"], "引数": ["r: レジストリ"], "戻り値": [], "副作用": ["対象項目を書き換える"], "エラー": []}
        def draft_id(r):
            self.entry("full.add")["id"] = "draft.add"

        for change in (
            duplicate_id, duplicate_mapping_id, unknown_trap, full_name_collision, full_names_collide_each_other,
            alias_collision, mapping_id_not_matching_mnemonic, full_only_with_mapping, bad_schema_version, full_names_not_strings,
            missing_execution_entry, draft_id,
        ):  # fmt: skip
            with self.subTest(change.__name__):
                registry = copy.deepcopy(self.registry)
                self.registry = registry
                change(registry)
                with self.assertRaises(RuntimeError):
                    self.load(registry)
                self.registry = _read("instruction_registry.json")


# {"責務": "Fullの受理・拒否が変わらないことを検査する", "フィールド": [], "副作用": [], "エラー": ["不一致はAssertionError"]}
class FullValidationTests(unittest.TestCase):
    """Full acceptance is unchanged; the definitions themselves are pinned in test_full_accept_set.py."""

    # {"責務": "Fullの検査の受理と拒否を確認する", "処理": ["正しいProgramを通す", "不正な命令を拒否させる"], "引数": [], "戻り値": [], "副作用": [], "エラー": ["不一致はAssertionError"]}
    def test_validation_accepts_and_rejects_as_before(self):
        instruction_set = InstructionSet()
        ok = Program([Instruction("Add", ("r1", 2, 3)), Instruction("Halt", ())])
        instruction_set.validate(ok)
        for opcode, operands in (
            ("Add", ("r1", 2)),
            ("Add", (1, 2, 3)),
            ("mulhu", ("r1", "r2", "r3")),
            ("Halt", ("r1",)),
        ):
            with self.subTest(opcode=opcode, operands=operands):
                with self.assertRaises(ValueError):
                    instruction_set.validate(Program([Instruction(opcode, operands)]))


if __name__ == "__main__":
    unittest.main()
