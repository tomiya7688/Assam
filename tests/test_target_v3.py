"""対応表schema v3(ターゲット表現力)のloader・expander検査。架空の表で確かめる。"""

import copy
import unittest

from assam.core_parser import CoreParser
from assam.translator import MappingExpander, TargetMappingLoader

BASE = {
    "schema_version": 3,
    "core_profile": {"name": "Assam Core", "version": "1"},
    "registry_schema_version": 3,
    "target": {
        "architecture": "toy",
        "profile": "v3",
        "byte_order": "big",
        "branch_delay_slots": 1,
        "features": ["div_native"],
    },
    "resources": {
        "scratch": ["t0"],
        "reserved": ["cr0"],
        "zero": "z",
        "register_map": {f"r{i}": f"x{i}" for i in range(1, 27)},
    },
    "mappings": [
        {
            "target_mapping_id": "assam.core.1.divu",
            "variants": [
                {
                    "when": {"target_has": {"feature": "div_native"}},
                    "sequence": [
                        {
                            "opcode": "bne",
                            "operands": [
                                {"kind": "core_reg", "index": 2},
                                {"kind": "target_reg", "name": "z"},
                                {"kind": "local_label", "name": "ok"},
                            ],
                        },
                        {"trap": "div_by_zero"},
                        {"label": "ok"},
                        {
                            "opcode": "divu",
                            "operands": [
                                {"kind": "core_reg", "index": 0},
                                {"kind": "core_reg", "index": 1},
                                {"kind": "core_reg", "index": 2},
                            ],
                        },
                    ],
                },
                {"when": {}, "unsupported": "no native divide"},
            ],
        },
        {
            "target_mapping_id": "assam.core.1.brz",
            "variants": [
                {
                    "when": {"target_is": {"byte_order": "big"}},
                    "sequence": [
                        {
                            "opcode": "cmpdi",
                            "operands": [
                                {"kind": "target_reg", "name": "cr0"},
                                {"kind": "core_reg", "index": 0},
                                {"kind": "imm", "value": 0},
                            ],
                        },
                        {
                            "opcode": "beq",
                            "operands": [
                                {"kind": "target_reg", "name": "cr0"},
                                {"kind": "core_label", "index": 1},
                            ],
                        },
                        {"delay": "nop"},
                    ],
                },
                {"when": {}, "unsupported": "big-endian only"},
            ],
        },
        {
            "target_mapping_id": "assam.core.1.trap",
            "variants": [
                {
                    "when": {},
                    "sequence": [
                        {
                            "trap": "explicit",
                            "operand": {"kind": "core_imm", "index": 0},
                        }
                    ],
                },
            ],
        },
    ],
}


def load(value):
    return TargetMappingLoader().load_dict(value)


def with_mapping(mnemonic, variants, slots=None):
    """BASEの一つのCore命令の表を差し替えた表を作る。"""
    value = copy.deepcopy(BASE)
    value["mappings"] = [
        m
        for m in value["mappings"]
        if m["target_mapping_id"] != f"assam.core.1.{mnemonic}"
    ]
    value["mappings"].append(
        {"target_mapping_id": f"assam.core.1.{mnemonic}", "variants": variants}
    )
    if slots is not None:
        value["target"]["branch_delay_slots"] = slots
    return value


class V3LoaderTest(unittest.TestCase):
    def test_defaults_and_v3_settings(self):
        mapping = load(BASE)
        self.assertEqual(mapping.target["byte_order"], "big")
        self.assertEqual(mapping.target["unaligned_access"], "native")
        self.assertEqual(mapping.target["features"], ["div_native"])

    def test_v2_rejects_v3_target_settings(self):
        value = copy.deepcopy(BASE)
        value["schema_version"] = 2
        with self.assertRaisesRegex(ValueError, "schema_version 3"):
            load(value)

    def test_v2_rejects_v3_items(self):
        value = copy.deepcopy(BASE)
        value["schema_version"] = 2
        value["target"] = {"architecture": "toy", "profile": "v2"}
        value["mappings"] = [
            {
                "target_mapping_id": "assam.core.1.divu",
                "variants": [{"when": {}, "sequence": [{"trap": "div_by_zero"}]}],
            }
        ]
        with self.assertRaisesRegex(ValueError, "schema_version 3"):
            load(value)

    def test_rejections(self):
        slot0 = {"opcode": "nop", "operands": []}
        cases = {
            "unknown feature": copy.deepcopy(BASE)
            | {"target": {"architecture": "t", "profile": "p", "features": ["magic"]}},
            "unknown setting value": copy.deepcopy(BASE)
            | {"target": {"architecture": "t", "profile": "p", "byte_order": "middle"}},
            "unknown trap kind": with_mapping(
                "divu", [{"when": {}, "sequence": [{"trap": "boom"}]}]
            ),
            "explicit trap without code": with_mapping(
                "divu", [{"when": {}, "sequence": [{"trap": "explicit"}]}]
            ),
            "operand on non-explicit trap": with_mapping(
                "divu",
                [
                    {
                        "when": {},
                        "sequence": [
                            {
                                "trap": "div_by_zero",
                                "operand": {"kind": "core_imm", "index": 0},
                            }
                        ],
                    }
                ],
            ),
            "undefined local label": with_mapping(
                "divu",
                [
                    {
                        "when": {},
                        "sequence": [
                            {
                                "opcode": "j",
                                "operands": [
                                    {"kind": "local_label", "name": "nowhere"}
                                ],
                            }
                        ],
                    }
                ],
            ),
            "duplicate label": with_mapping(
                "divu",
                [{"when": {}, "sequence": [{"label": "a"}, {"label": "a"}, slot0]}],
            ),
            "delay on zero-slot target": with_mapping(
                "divu", [{"when": {}, "sequence": [slot0, {"delay": "nop"}]}], slots=0
            ),
            "delay fill is not allowed yet": with_mapping(
                "divu", [{"when": {}, "sequence": [slot0, {"delay": "fill"}]}]
            ),
            "unknown target setting": with_mapping(
                "divu",
                [{"when": {"target_is": {"endian": "big"}}, "sequence": [slot0]}],
            ),
            "expansion too long": with_mapping(
                "divu", [{"when": {}, "sequence": [slot0] * 33}]
            ),
            "control transfer without delay on slot target": with_mapping(
                "brz",
                [
                    {
                        "when": {},
                        "sequence": [
                            {
                                "opcode": "beq",
                                "operands": [
                                    {"kind": "core_reg", "index": 0},
                                    {"kind": "core_label", "index": 1},
                                ],
                            }
                        ],
                    }
                ],
            ),
        }
        for name, value in cases.items():
            with self.subTest(name):
                with self.assertRaises(ValueError):
                    load(value)

    def test_condition_rejections(self):
        cmp_ops = [
            {
                "opcode": "cmp",
                "operands": [
                    {"kind": "core_reg", "index": 0},
                    {"kind": "core_reg", "index": 1},
                ],
            }
        ]
        cases = {
            "condition without spelling": with_mapping(
                "divu",
                [
                    {
                        "when": {},
                        "sequence": cmp_ops
                        + [
                            {
                                "opcode": "b.{cond}",
                                "cond": "gt",
                                "operands": [{"kind": "local_label", "name": "x"}],
                            }
                        ],
                    }
                ],
            ),
            "template without cond key": with_mapping(
                "divu",
                [
                    {
                        "when": {},
                        "sequence": cmp_ops + [{"opcode": "b.{cond}", "operands": []}],
                    }
                ],
            ),
            "cond key without template": with_mapping(
                "divu",
                [
                    {
                        "when": {},
                        "sequence": cmp_ops
                        + [{"opcode": "b.eq", "cond": "eq", "operands": []}],
                    }
                ],
            ),
            "unknown cond operand": with_mapping(
                "divu",
                [
                    {
                        "when": {},
                        "sequence": [
                            {
                                "opcode": "cset",
                                "operands": [
                                    {"kind": "core_reg", "index": 0},
                                    {"kind": "cond", "name": "gt"},
                                ],
                            }
                        ],
                    }
                ],
            ),
        }
        cases["unknown condition name in target"] = copy.deepcopy(BASE) | {
            "target": {"architecture": "t", "profile": "p", "conditions": {"zz": "x"}}
        }
        for name, value in cases.items():
            with self.subTest(name):
                with self.assertRaises(ValueError):
                    load(value)

    def test_condition_spelling_expands(self):
        # 条件の綴りはtarget.conditionsで決まる(ltu -> lo)
        value = with_mapping(
            "brz",
            [
                {
                    "when": {},
                    "sequence": [
                        {
                            "opcode": "b.{cond}",
                            "cond": "ltu",
                            "operands": [{"kind": "core_label", "index": 1}],
                        }
                    ],
                }
            ],
        )
        value["target"]["conditions"] = {"ltu": "lo"}
        value["target"]["branch_delay_slots"] = 0  # 遅延スロットの無い表として検査
        mapping = load(value)
        expanded = MappingExpander(mapping).expand(
            CoreParser().parse("t:\nbrz r1, t\n")
        )
        self.assertEqual([(i.opcode, i.operands) for i in expanded], [("b.lo", ("t",))])

    def test_labels_do_not_count_toward_expansion_limit(self):
        sequence = [{"label": f"l{i}"} for i in range(40)] + [
            {"opcode": "nop", "operands": []}
        ] * 32
        load(with_mapping("divu", [{"when": {}, "sequence": sequence}]))


class V3ExpanderTest(unittest.TestCase):
    def expand(self, value, text):
        mapping = load(value)
        return [
            (i.opcode, i.operands)
            for i in MappingExpander(mapping).expand(CoreParser().parse(text))
        ]

    def test_trap_and_local_label_expansion(self):
        # r2が0なら trap、そうでなければ除算。局所ラベルは命令indexで一意にする
        self.assertEqual(
            self.expand(BASE, "divu r3, r1, r2\n"),
            [
                ("bne", ("x2", "z", "L0.ok")),
                ("assam_trap", (0,)),
                ("label", ("L0.ok",)),
                ("divu", ("x3", "x1", "x2")),
            ],
        )

    def test_local_labels_stay_unique_across_instructions(self):
        result = self.expand(BASE, "divu r3, r1, r2\ndivu r4, r1, r2\n")
        labels = [operands[0] for opcode, operands in result if opcode == "label"]
        self.assertEqual(labels, ["L0.ok", "L1.ok"])

    def test_target_setting_selects_variant(self):
        value = copy.deepcopy(BASE)
        value["target"]["byte_order"] = "little"
        with self.assertRaisesRegex(Exception, "big-endian only"):
            self.expand(value, "t:\nbrz r1, t\n")

    def test_feature_selects_variant(self):
        value = copy.deepcopy(BASE)
        value["target"]["features"] = []
        with self.assertRaisesRegex(Exception, "no native divide"):
            self.expand(value, "divu r3, r1, r2\n")

    def test_explicit_trap_carries_code(self):
        self.assertEqual(self.expand(BASE, "trap 9\n"), [("assam_trap", (4, 9))])

    def test_delay_slot_nop_follows_the_branch(self):
        result = self.expand(BASE, "t:\nbrz r1, t\n")
        # Coreのラベル(t)は展開結果に出さない。配置は呼出し側の責務
        self.assertEqual(
            result, [("cmpdi", ("cr0", "x1", 0)), ("beq", ("cr0", "t")), ("nop", ())]
        )


if __name__ == "__main__":
    unittest.main()
