"""対応表v2のloader・expander・資源割当て(WP-C1)。架空のfixture表で検査する。"""

import copy
import unittest

from assam.core_parser import CoreParser
from assam.translator import (
    MappingExpander,
    ResourceMap,
    TargetMappingLoader,
    TranslationError,
    UnsupportedCoreInstruction,
)

FIXTURE = {
    "schema_version": 2,
    "core_profile": {"name": "Assam Core", "version": "1"},
    "registry_schema_version": 3,
    "target": {"architecture": "fixture", "profile": "toy"},
    "resources": {
        "scratch": ["t0", "t1"],
        "reserved": ["sp"],
        "register_map": {"r1": "x10", "r2": "x11", "r3": "x12", "r4": "x13"},
        "zero": "x0",
    },
    "mappings": [
        {
            "target_mapping_id": "assam.core.1.add",
            "variants": [
                {
                    "when": {},
                    "sequence": [
                        {
                            "opcode": "add",
                            "operands": [
                                {"kind": "core_reg", "index": 0},
                                {"kind": "core_reg", "index": 1},
                                {"kind": "core_reg", "index": 2},
                            ],
                        }
                    ],
                }
            ],
        },
        {
            "target_mapping_id": "assam.core.1.const",
            "variants": [
                {
                    "when": {"imm_fits_signed": {"operand": 1, "bits": 12}},
                    "sequence": [
                        {
                            "opcode": "addi",
                            "operands": [
                                {"kind": "core_reg", "index": 0},
                                {"kind": "target_reg", "name": "x0"},
                                {"kind": "core_imm", "index": 1},
                            ],
                        }
                    ],
                },
                {
                    "when": {},
                    "sequence": [
                        {
                            "opcode": "lui_big",
                            "operands": [
                                {"kind": "core_reg", "index": 0},
                                {"kind": "core_imm", "index": 1},
                            ],
                        }
                    ],
                },
            ],
        },
        {
            "target_mapping_id": "assam.core.1.brz",
            "variants": [
                {
                    "when": {},
                    "sequence": [
                        {
                            "opcode": "beq",
                            "operands": [
                                {"kind": "core_reg", "index": 0},
                                {"kind": "target_reg", "name": "x0"},
                                {"kind": "core_label", "index": 1},
                            ],
                        }
                    ],
                }
            ],
        },
        {
            "target_mapping_id": "assam.core.1.divs",
            "variants": [
                {
                    "when": {},
                    "unsupported": "needs MIN/-1 and zero-divisor checks (WP-C2)",
                }
            ],
        },
        {
            "target_mapping_id": "assam.core.1.hcall",
            "variants": [
                {
                    "when": {},
                    "sequence": [{"abi_helper": {"kind": "core_imm", "index": 0}}],
                }
            ],
        },
        {
            "target_mapping_id": "assam.core.1.halt",
            "variants": [{"when": {}, "sequence": [{"opcode": "ret", "operands": []}]}],
        },
    ],
}


def mapping_with(**changes):
    value = copy.deepcopy(FIXTURE)
    for path, new in changes.items():
        keys = path.split(".")
        target = value
        for key in keys[:-1]:
            target = target[int(key)] if key.isdigit() else target[key]
        last = keys[-1]
        if new is ...:
            del target[int(last) if last.isdigit() else last]
        else:
            target[int(last) if last.isdigit() else last] = new
    return value


class LoaderTest(unittest.TestCase):
    def load(self, value):
        return TargetMappingLoader().load_dict(value)

    def test_accepts_fixture(self):
        mapping = self.load(FIXTURE)
        self.assertEqual(mapping.target["architecture"], "fixture")
        self.assertEqual(mapping.target["branch_delay_slots"], 0)
        self.assertIn("add", mapping.variants)

    def test_rejections(self):
        cases = {
            "schema": mapping_with(schema_version=1),
            "profile": mapping_with(
                core_profile={"name": "Assam Core", "version": "draft"}
            ),
            "registry": mapping_with(registry_schema_version=2),
            "unknown id": mapping_with(
                **{"mappings.0.target_mapping_id": "assam.core.1.nosuch"}
            ),
            "duplicate": mapping_with(
                **{"mappings.1.target_mapping_id": "assam.core.1.add"}
            ),
            "unknown predicate": mapping_with(
                **{"mappings.1.variants.0.when": {"loop": {}}}
            ),
            "imm on register": mapping_with(
                **{
                    "mappings.1.variants.0.when": {
                        "imm_fits_signed": {"operand": 0, "bits": 12}
                    }
                }
            ),
            "same_register on immediate": mapping_with(
                **{
                    "mappings.1.variants.0.when": {
                        "same_register": {"operands": [0, 1]}
                    }
                }
            ),
            "operand out of range": mapping_with(
                **{
                    "mappings.0.variants.0.sequence.0.operands.0": {
                        "kind": "core_reg",
                        "index": 3,
                    }
                }
            ),
            "core_reg on immediate": mapping_with(
                **{
                    "mappings.1.variants.1.sequence.0.operands.0": {
                        "kind": "core_reg",
                        "index": 1,
                    }
                }
            ),
            "core_label on register": mapping_with(
                **{
                    "mappings.2.variants.0.sequence.0.operands.1": {
                        "kind": "core_label",
                        "index": 0,
                    }
                }
            ),
            "undeclared target": mapping_with(
                **{
                    "mappings.1.variants.0.sequence.0.operands.1": {
                        "kind": "target_reg",
                        "name": "x99",
                    }
                }
            ),
            "scratch range": mapping_with(
                **{
                    "mappings.0.variants.0.sequence.0.operands.0": {
                        "kind": "scratch",
                        "index": 5,
                    }
                }
            ),
            "unsupported with sequence": mapping_with(
                **{"mappings.3.variants.0.sequence": [{"opcode": "x", "operands": []}]}
            ),
            "abi helper on register": mapping_with(
                **{
                    "mappings.4.variants.0.sequence.0.abi_helper": {
                        "kind": "core_reg",
                        "index": 0,
                    }
                }
            ),
            "bad r0 key": mapping_with(**{"resources.register_map": {"r0": "x1"}}),
            "duplicate resource": mapping_with(**{"resources.scratch": ["x10", "t1"]}),
        }
        for name, value in cases.items():
            with self.subTest(name):
                with self.assertRaises(ValueError):
                    self.load(value)


class ExpanderTest(unittest.TestCase):
    def expand(self, text):
        mapping = TargetMappingLoader().load_dict(FIXTURE)
        return MappingExpander(mapping).expand(CoreParser().parse(text))

    def test_expands_with_predicates_and_resources(self):
        expanded = self.expand(
            "const r1, 5\nconst r2, 4096\nadd r3, r1, r2\nadd r4, r0, r0\nhalt\n"
        )
        self.assertEqual(
            [(i.opcode, i.operands) for i in expanded],
            [
                ("addi", ("x10", "x0", 5)),
                ("lui_big", ("x11", 4096)),
                ("add", ("x12", "x10", "x11")),
                ("add", ("x13", "x0", "x0")),
                ("ret", ()),
            ],
        )

    def test_labels_and_helper_calls_are_symbolic(self):
        expanded = self.expand("start:\nconst r1, 1\nbrz r1, start\nhcall 7\nhalt\n")
        self.assertEqual(expanded[1].opcode, "beq")
        self.assertEqual(expanded[1].operands, ("x10", "x0", "start"))
        self.assertEqual(expanded[2].opcode, "assam_helper")
        self.assertEqual(expanded[2].operands, (7,))

    def test_unsupported_variants_are_explicit(self):
        with self.assertRaisesRegex(UnsupportedCoreInstruction, "WP-C2"):
            self.expand("const r1, 1\nconst r2, 1\ndivs r3, r1, r2\nhalt\n")

    def test_r0_needs_zero_register(self):
        value = mapping_with(
            **{
                "resources.zero": ...,
                "mappings.1.variants.0.sequence.0.operands.1": {
                    "kind": "target_reg",
                    "name": "x10",
                },
                "mappings.2.variants.0.sequence.0.operands.1": {
                    "kind": "target_reg",
                    "name": "x10",
                },
            }
        )
        mapping = TargetMappingLoader().load_dict(value)
        with self.assertRaisesRegex(TranslationError, "zero register"):
            MappingExpander(mapping).expand(
                CoreParser().parse("add r1, r0, r0\nhalt\n")
            )

    def test_missing_mapping_is_reported(self):
        value = mapping_with(**{"mappings": FIXTURE["mappings"][:1]})
        mapping = TargetMappingLoader().load_dict(value)
        with self.assertRaisesRegex(UnsupportedCoreInstruction, "no mapping"):
            MappingExpander(mapping).expand(CoreParser().parse("halt\n"))

    def test_resource_map_checks(self):
        with self.assertRaises(TranslationError):
            ResourceMap({"r1": "x1"}, scratch=["x1"])
        resources = ResourceMap({"r1": "x10"}, zero="x0")
        self.assertTrue(resources.declares("x0"))
        self.assertFalse(resources.declares("x99"))


if __name__ == "__main__":
    unittest.main()
