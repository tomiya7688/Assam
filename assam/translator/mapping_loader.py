"""対応表(v2/v3・JSON)を読み、Core v1の定義と資源・ターゲット設定に照合して検査する。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from ..instruction_set import InstructionSet
from .predicates import (
    COND_NAMES,
    FEATURES,
    IMMEDIATE_KINDS,
    REGISTER_KINDS,
    TARGET_PREDICATES,
    TARGET_SETTINGS,
    PredicateEvaluator,
)
from .resources import ResourceMap
from .trap_ids import TRAP_IDS

SUPPORTED_VERSIONS = (2, 3, 4, 5)
MAX_ITEMS_PER_INSTRUCTION = 32  # 1つのCore命令の展開上限(label除く)。設計 §4.4
CONTROL_MNEMONICS = {
    "brz",
    "brnz",
    "jal",
    "jr",
}  # Coreの制御命令(派生のbeq等は基底の列になる: PRO-28)
_TOP_KEYS = {
    "schema_version",
    "core_profile",
    "registry_schema_version",
    "target",
    "resources",
    "mappings",
}
_REQUIRED_TARGET = {"architecture", "profile"}
_OPTIONAL_TARGET = set(TARGET_SETTINGS) | {"features", "conditions"}
_COND_TEMPLATE = "{cond}"
_REF_KINDS = {
    "next_index",
    "core_reg",
    "core_slot",
    "core_imm",
    "core_label",
    "target_reg",
    "scratch",
    "imm",
    "local_label",
    "abi",
    "cond",
}


# {"責務": "検査済みの対応表を保持する", "フィールド": ["target: ターゲット設定(既定値を補ったもの)", "resources: ResourceMap", "variants: Core命令のmnemonicから、検査済みのvariantの列"], "副作用": [], "エラー": []}
@dataclass(frozen=True)
class TargetMapping:
    target: dict
    resources: ResourceMap
    variants: dict


# {"責務": "対応表を読み込み、Core v1定義・資源・ターゲット設定に照らして検査する", "処理": ["JSONを読む", "版とトップレベルの鍵を検査", "ターゲット設定の既定値を補い検査", "資源表を作る", "各mappingのvariantを命令定義と照合"], "フィールド": ["_definitions: Core v1命令定義", "_mapping_ids: target_mapping_idからCore命令名", "_version: 読込み中の表の版", "_target: 読込み中のターゲット設定"], "副作用": ["ファイルを読む(パス指定時)"], "エラー": ["不正な表はValueError"]}
class TargetMappingLoader:
    # {"責務": "loaderを初期化する", "処理": ["Core v1定義とtarget_mapping_idの対応を作る"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def __init__(self) -> None:
        self._definitions = InstructionSet().core_v1_definitions()
        self._mapping_ids = {
            entry["target_mapping_id"]: name
            for name, entry in self._definitions.items()
        }
        self._version = 2
        self._target: dict = {}

    # {"責務": "ファイルから対応表を読んで検査する", "処理": ["JSONを読む", "load_dictへ渡す"], "引数": ["path: 対応表JSONのパス"], "戻り値": ["TargetMapping"], "副作用": ["ファイルを読む"], "エラー": ["読込み・検査の失敗でValueError"]}
    def load(self, path: Path) -> TargetMapping:
        try:
            value = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"cannot read target mapping: {exc}") from exc
        return self.load_dict(value)

    # {"責務": "対応表のdictを検査する", "処理": ["版と鍵を検査", "ターゲット設定を検査して既定値を補う", "資源表を作る", "mappingごとにvariantを検査"], "引数": ["value: 対応表のdict"], "戻り値": ["TargetMapping"], "副作用": [], "エラー": ["不正でValueError"]}
    def load_dict(self, value) -> TargetMapping:
        if not isinstance(value, dict) or set(value) != _TOP_KEYS:
            raise ValueError(
                "target mapping must contain exactly: " + ", ".join(sorted(_TOP_KEYS))
            )
        if value["schema_version"] not in SUPPORTED_VERSIONS:
            raise ValueError("unsupported target mapping schema_version")
        self._version = value["schema_version"]
        if value["core_profile"] != {"name": "Assam Core", "version": "1"}:
            raise ValueError("target mapping core_profile must identify Assam Core v1")
        if value["registry_schema_version"] != 3:
            raise ValueError("target mapping must reference registry schema 3")
        self._target = self._target_settings(value["target"])
        resources = self._resources(value["resources"])
        if "frame" in resources.abi and self._version < 4:
            raise ValueError("resources.abi.frame needs schema_version 4")
        if not isinstance(value["mappings"], list):
            raise ValueError("mappings must be a list")
        variants: dict[str, list] = {}
        for mapping in value["mappings"]:
            mnemonic = self._mnemonic(mapping)
            if mnemonic in variants:
                raise ValueError(f"duplicate mapping for {mnemonic}")
            variants[mnemonic] = [
                self._variant(mnemonic, item, resources) for item in mapping["variants"]
            ]
        return TargetMapping(dict(self._target), resources, variants)

    # {"責務": "ターゲット設定を検査し、既定値を補う", "処理": ["必須と任意の鍵を検査", "v2表では任意の鍵を拒否", "値の範囲と機能名を検査"], "引数": ["value: targetのdict"], "戻り値": ["既定値を補ったターゲット設定dict"], "副作用": [], "エラー": ["不正でValueError"]}
    def _target_settings(self, value) -> dict:
        if (
            not isinstance(value, dict)
            or not _REQUIRED_TARGET <= set(value)
            or not set(value) <= _REQUIRED_TARGET | _OPTIONAL_TARGET
        ):
            raise ValueError(
                "target must contain architecture and profile, and optional v3 settings"
            )
        if not all(
            isinstance(value[key], str) and value[key] for key in _REQUIRED_TARGET
        ):
            raise ValueError(
                "target architecture and profile must be non-empty strings"
            )
        if self._version == 2 and set(value) - _REQUIRED_TARGET:
            raise ValueError(
                "target settings other than architecture and profile need schema_version 3"
            )
        settings = {"architecture": value["architecture"], "profile": value["profile"]}
        defaults = {
            "byte_order": "little",
            "unaligned_access": "native",
            "branch_delay_slots": 0,
        }
        for key, default in defaults.items():
            chosen = value.get(key, default)
            if chosen not in TARGET_SETTINGS[key]:
                raise ValueError(f"target {key} must be one of {TARGET_SETTINGS[key]}")
            settings[key] = chosen
        features = value.get("features", [])
        if (
            not isinstance(features, list)
            or len(set(features)) != len(features)
            or not all(f in FEATURES for f in features)
        ):
            raise ValueError(f"target features must be unique names from {FEATURES}")
        settings["features"] = list(features)
        conditions = value.get("conditions", {})
        if (
            not isinstance(conditions, dict)
            or not set(conditions) <= set(COND_NAMES)
            or not all(isinstance(v, str) and v for v in conditions.values())
        ):
            raise ValueError(
                f"target conditions must map some of {COND_NAMES} to non-empty spellings"
            )
        settings["conditions"] = dict(conditions)
        return settings

    # {"責務": "資源表の形を検査して作る", "処理": ["鍵を検査", "ResourceMapを作る"], "引数": ["value: resourcesのdict"], "戻り値": ["ResourceMap"], "副作用": [], "エラー": ["不正でValueError"]}
    @staticmethod
    def _resources(value) -> ResourceMap:
        allowed = {"scratch", "reserved", "register_map", "zero", "abi"}
        if (
            not isinstance(value, dict)
            or not set(value) <= allowed
            or not {"scratch", "reserved", "register_map"} <= set(value)
        ):
            raise ValueError(
                "resources must contain scratch, reserved, register_map and optionally zero, abi"
            )
        zero = value.get("zero")
        if zero is not None and not isinstance(zero, str):
            raise ValueError("resources.zero must be a string")
        abi = value.get("abi", {})
        if not isinstance(abi, dict) or not all(
            isinstance(v, str) and v for v in abi.values()
        ):
            raise ValueError("resources.abi must map ABI names to register names")
        return ResourceMap(
            value["register_map"], value["scratch"], value["reserved"], zero, abi
        )

    # {"責務": "mappingのtarget_mapping_idからCore命令名を得る", "処理": ["形式を検査", "Core v1のidに含まれるか確認", "variantsの形を確認"], "引数": ["mapping: mappingのdict"], "戻り値": ["Core命令名"], "副作用": [], "エラー": ["不正でValueError"]}
    def _mnemonic(self, mapping) -> str:
        if not isinstance(mapping, dict) or set(mapping) != {
            "target_mapping_id",
            "variants",
        }:
            raise ValueError("mapping must contain target_mapping_id and variants")
        mapping_id = mapping["target_mapping_id"]
        if mapping_id not in self._mapping_ids:
            raise ValueError(f"unknown Core target_mapping_id: {mapping_id!r}")
        if not isinstance(mapping["variants"], list) or not mapping["variants"]:
            raise ValueError(f"{mapping_id}: variants must be a non-empty list")
        return self._mapping_ids[mapping_id]

    # {"責務": "1つのvariantを検査する(述語・sequence・ラベル・展開上限・遅延スロット)", "処理": ["述語を検査(v2では目標設定の述語を拒否)", "unsupportedかsequenceかを検査", "ラベルの一意性と参照先を検査", "展開上限(32項目)を検査", "遅延スロットの有無を検査"], "引数": ["mnemonic: Core命令名", "item: variantのdict", "resources: 資源表"], "戻り値": ["検査済みvariant dict"], "副作用": [], "エラー": ["不正でValueError"]}
    def _variant(self, mnemonic: str, item, resources: ResourceMap) -> dict:
        kinds = [operand["kind"] for operand in self._definitions[mnemonic]["operands"]]
        if not isinstance(item, dict) or "when" not in item:
            raise ValueError(f"{mnemonic}: variant must contain when")
        checked = PredicateEvaluator.check_declaration(item["when"], kinds, mnemonic)
        if self._version == 2 and any(name in TARGET_PREDICATES for name, _ in checked):
            raise ValueError(f"{mnemonic}: target predicates need schema_version 3")
        if "unsupported" in item:
            if (
                set(item) != {"when", "unsupported"}
                or not isinstance(item["unsupported"], str)
                or not item["unsupported"]
            ):
                raise ValueError(
                    f"{mnemonic}: unsupported variant must have a non-empty reason only"
                )
            return {"checked": checked, "unsupported": item["unsupported"]}
        if (
            set(item) != {"when", "sequence"}
            or not isinstance(item["sequence"], list)
            or not item["sequence"]
        ):
            raise ValueError(
                f"{mnemonic}: variant needs a non-empty sequence or an unsupported reason"
            )
        sequence = [
            self._step(mnemonic, step, kinds, resources) for step in item["sequence"]
        ]
        self._check_labels(mnemonic, sequence)
        instructions = [step for step in sequence if "label" not in step]
        if len(instructions) > MAX_ITEMS_PER_INSTRUCTION:
            raise ValueError(
                f"{mnemonic}: expansion exceeds {MAX_ITEMS_PER_INSTRUCTION} items"
            )
        self._check_delay(mnemonic, sequence)
        return {"checked": checked, "sequence": sequence}

    # {"責務": "sequenceのラベル定義と参照先を検査する", "処理": ["定義の重複を検査", "local_labelの参照先が同じvariant内にあるか検査"], "引数": ["mnemonic: Core命令名", "sequence: 検査済みの項目列"], "戻り値": [], "副作用": [], "エラー": ["不正でValueError"]}
    def _check_labels(self, mnemonic: str, sequence) -> None:
        defined = [step["label"] for step in sequence if "label" in step]
        if len(set(defined)) != len(defined):
            raise ValueError(f"{mnemonic}: duplicate label in variant")
        referenced = set()
        for step in sequence:
            for name in _local_label_names(step):
                referenced.add(name)
        missing = referenced - set(defined)
        if missing:
            raise ValueError(
                f"{mnemonic}: local label {sorted(missing)[0]!r} is not defined in the variant"
            )

    # {"責務": "遅延スロットの宣言と表の設定が一致するか検査する", "処理": ["delay項目は遅延スロットありの表だけ", "遅延スロットありの表では、制御命令のvariantにdelay項目が必要"], "引数": ["mnemonic: Core命令名", "sequence: 検査済みの項目列"], "戻り値": [], "副作用": [], "エラー": ["不一致でValueError"]}
    def _check_delay(self, mnemonic: str, sequence) -> None:
        has_delay = any("delay" in step for step in sequence)
        slots = self._target["branch_delay_slots"]
        if has_delay and slots == 0:
            raise ValueError(
                f"{mnemonic}: delay item needs a target with branch_delay_slots 1"
            )
        if slots == 1 and mnemonic in CONTROL_MNEMONICS and not has_delay:
            raise ValueError(
                f"{mnemonic}: a control transfer needs a delay item on this target"
            )

    # {"責務": "sequenceの1項目を検査する(命令・abi_helper・label・trap・delay)", "処理": ["項目の形を判定", "命令はopcodeとoperandを検査", "trapは種別とoperandの組合せを検査", "delayは既定値nopだけ許す"], "引数": ["mnemonic: Core命令名", "step: 項目のdict", "kinds: Core operand種別の列", "resources: 資源表"], "戻り値": ["検査済みの項目dict"], "副作用": [], "エラー": ["不正でValueError"]}
    def _step(self, mnemonic: str, step, kinds, resources: ResourceMap) -> dict:
        if not isinstance(step, dict):
            raise ValueError(f"{mnemonic}: sequence item must be an object")
        if set(step) == {"label"}:
            if self._version == 2:
                raise ValueError(f"{mnemonic}: label items need schema_version 3")
            if not isinstance(step["label"], str) or not step["label"]:
                raise ValueError(f"{mnemonic}: label must be a non-empty string")
            return {"label": step["label"]}
        if set(step) == {"exit"}:
            if self._version == 2:
                raise ValueError(f"{mnemonic}: exit items need schema_version 3")
            if step["exit"] != "halt":
                raise ValueError(f"{mnemonic}: exit must be halt")
            return {"exit": "halt"}
        if set(step) == {"index_jump"}:
            # {"index_jump": 参照}: 参照された核レジスタの値(命令index)へ飛ぶ(PRO-39)
            if self._version < 5:
                raise ValueError(f"{mnemonic}: index_jump items need schema_version 5")
            reference = self._reference(mnemonic, step["index_jump"], kinds, resources)
            if reference["kind"] not in ("core_reg", "scratch"):
                raise ValueError(
                    f"{mnemonic}: index_jump must refer to a register (core_reg or scratch)"
                )
            return {"index_jump": reference}
        if "trap" in step:
            return self._trap(mnemonic, step, kinds, resources)
        if "delay" in step:
            if self._version == 2 or set(step) != {"delay"} or step["delay"] != "nop":
                raise ValueError(
                    f'{mnemonic}: delay item must be {{"delay": "nop"}} with schema_version 3'
                )
            return {"delay": "nop"}
        if set(step) == {"abi_helper"}:
            reference = self._reference(mnemonic, step["abi_helper"], kinds, resources)
            if reference["kind"] != "core_imm":
                raise ValueError(
                    f"{mnemonic}: abi_helper must refer to an immediate Core operand"
                )
            return {"abi_helper": reference}
        if "cond" in step or _COND_TEMPLATE in str(step.get("opcode", "")):
            return self._conditional_step(mnemonic, step, kinds, resources)
        if (
            set(step) != {"opcode", "operands"}
            or not isinstance(step["opcode"], str)
            or not step["opcode"]
        ):
            raise ValueError(f"{mnemonic}: sequence item needs opcode and operands")
        if not isinstance(step["operands"], list):
            raise ValueError(f"{mnemonic}: operands must be a list")
        return {
            "opcode": step["opcode"],
            "operands": [
                self._reference(mnemonic, operand, kinds, resources)
                for operand in step["operands"]
            ],
        }

    # {"責務": "条件付きの命令項目(命令名テンプレート{cond}とcond鍵)を検査する", "処理": ["v3だけ許す", "cond鍵の値が既知の条件か、targetに綴りがあるか検査", "命令名に{cond}があればcond鍵が必要、無ければ禁止"], "引数": ["mnemonic: Core命令名", "step: 項目のdict", "kinds: Core operand種別", "resources: 資源表"], "戻り値": ["検査済みの項目dict"], "副作用": [], "エラー": ["不正でValueError"]}
    def _conditional_step(
        self, mnemonic: str, step, kinds, resources: ResourceMap
    ) -> dict:
        if self._version == 2:
            raise ValueError(f"{mnemonic}: condition items need schema_version 3")
        if set(step) != {"opcode", "operands", "cond"} or not isinstance(
            step["opcode"], str
        ):
            raise ValueError(
                f"{mnemonic}: conditional item needs opcode, operands and cond"
            )
        if (
            step["cond"] not in COND_NAMES
            or step["cond"] not in self._target["conditions"]
        ):
            raise ValueError(
                f"{mnemonic}: condition {step['cond']!r} has no spelling in target.conditions"
            )
        if _COND_TEMPLATE not in step["opcode"]:
            raise ValueError(
                f"{mnemonic}: a cond key needs the {{cond}} template in the opcode"
            )
        if not isinstance(step["operands"], list):
            raise ValueError(f"{mnemonic}: operands must be a list")
        return {
            "opcode": step["opcode"],
            "cond": step["cond"],
            "operands": [
                self._reference(mnemonic, operand, kinds, resources)
                for operand in step["operands"]
            ],
        }

    # {"責務": "trap項目を検査する", "処理": ["v3だけ許す", "種別はTRAP_IDSにあるか確認", "operandはexplicitのcode(core_imm)だけ許す"], "引数": ["mnemonic: Core命令名", "step: trap項目", "kinds: Core operand種別", "resources: 資源表"], "戻り値": ["検査済みのtrap項目"], "副作用": [], "エラー": ["不正でValueError"]}
    def _trap(self, mnemonic: str, step, kinds, resources: ResourceMap) -> dict:
        if self._version == 2:
            raise ValueError(f"{mnemonic}: trap items need schema_version 3")
        if set(step) - {"trap", "operand"} or step["trap"] not in TRAP_IDS:
            raise ValueError(f"{mnemonic}: trap must name a Core trap kind")
        if "operand" in step:
            # explicitはコード、unknown_helperは未登録のhelper番号を運ぶ(PRO-43)
            if step["trap"] not in ("explicit", "unknown_helper"):
                raise ValueError(
                    f"{mnemonic}: only the explicit and unknown_helper traps take an operand"
                )
            return {
                "trap": step["trap"],
                "operand": self._reference(mnemonic, step["operand"], kinds, resources),
            }
        if step["trap"] == "explicit":
            raise ValueError(f"{mnemonic}: explicit trap needs a code operand")
        return {"trap": step["trap"]}

    # {"責務": "operand参照を検査する", "処理": ["参照種別の鍵を検査", "Core operandの位置と種別の整合を検査", "target_regは宣言済みか検査", "scratchとlocal_labelの形を検査"], "引数": ["mnemonic: Core命令名", "reference: 参照のdict", "kinds: Core operand種別の列", "resources: 資源表"], "戻り値": ["検査済みの参照dict"], "副作用": [], "エラー": ["不正でValueError"]}
    def _reference(
        self, mnemonic: str, reference, kinds, resources: ResourceMap
    ) -> dict:
        if not isinstance(reference, dict) or reference.get("kind") not in _REF_KINDS:
            raise ValueError(f"{mnemonic}: unknown operand reference")
        kind = reference["kind"]
        if kind == "next_index":
            # 次の命令のindex(jalのリンク値)。値は展開のときに決まる(PRO-41)
            if self._version < 5:
                raise ValueError(f"{mnemonic}: next_index needs schema_version 5")
            if set(reference) != {"kind"}:
                raise ValueError(f"{mnemonic}: next_index takes no other keys")
            return {"kind": "next_index"}
        if kind == "core_slot":
            if self._version < 4:
                raise ValueError(f"{mnemonic}: core_slot needs schema_version 4")
            if (
                set(reference) != {"kind", "index"}
                or type(reference["index"]) is not int
            ):
                raise ValueError(f"{mnemonic}: core_slot needs an integer index")
            if "frame" not in resources.abi:
                raise ValueError(f"{mnemonic}: core_slot needs resources.abi.frame")
            position = reference["index"]
            if not 0 <= position < len(kinds) or kinds[position] not in REGISTER_KINDS:
                raise ValueError(
                    f"{mnemonic}: core_slot must refer to a register Core operand"
                )
            return reference
        if kind in {"core_reg", "core_imm", "core_label"}:
            if kind == "core_reg" and "frame" in resources.abi:
                raise ValueError(
                    f"{mnemonic}: a frame-mode table must use core_slot, not core_reg"
                )
            if (
                set(reference) != {"kind", "index"}
                or type(reference["index"]) is not int
            ):
                raise ValueError(f"{mnemonic}: {kind} needs an integer index")
            position = reference["index"]
            if not 0 <= position < len(kinds):
                raise ValueError(
                    f"{mnemonic}: Core operand index {position} is out of range"
                )
            expected = {
                "core_reg": REGISTER_KINDS,
                "core_imm": IMMEDIATE_KINDS,
                "core_label": {"symbol"},
            }[kind]
            if kinds[position] not in expected:
                raise ValueError(
                    f"{mnemonic}: {kind} does not match operand kind {kinds[position]!r}"
                )
            return reference
        if kind == "target_reg":
            if set(reference) != {"kind", "name"} or not isinstance(
                reference["name"], str
            ):
                raise ValueError(f"{mnemonic}: target_reg needs a name")
            if not resources.declares(reference["name"]):
                raise ValueError(
                    f"{mnemonic}: target register {reference['name']!r} is not declared"
                )
            return reference
        if kind == "scratch":
            if (
                set(reference) != {"kind", "index"}
                or type(reference["index"]) is not int
            ):
                raise ValueError(f"{mnemonic}: scratch needs an integer index")
            if not 0 <= reference["index"] < len(resources.scratch):
                raise ValueError(f"{mnemonic}: scratch index is out of range")
            return reference
        if kind == "cond":
            if self._version == 2:
                raise ValueError(
                    f"{mnemonic}: condition operands need schema_version 3"
                )
            if (
                set(reference) != {"kind", "name"}
                or reference["name"] not in COND_NAMES
            ):
                raise ValueError(f"{mnemonic}: cond needs a known condition name")
            if reference["name"] not in self._target["conditions"]:
                raise ValueError(
                    f"{mnemonic}: condition {reference['name']!r} has no spelling in target.conditions"
                )
            return reference
        if kind == "abi":
            if self._version == 2:
                raise ValueError(f"{mnemonic}: abi references need schema_version 3")
            if (
                set(reference) != {"kind", "name"}
                or reference["name"] not in resources.abi
            ):
                raise ValueError(
                    f"{mnemonic}: abi reference must name a declared ABI resource"
                )
            return reference
        if kind == "local_label":
            if self._version == 2:
                raise ValueError(f"{mnemonic}: local labels need schema_version 3")
            if (
                set(reference) != {"kind", "name"}
                or not isinstance(reference["name"], str)
                or not reference["name"]
            ):
                raise ValueError(f"{mnemonic}: local_label needs a name")
            return reference
        if set(reference) != {"kind", "value"} or type(reference["value"]) is not int:
            raise ValueError(f"{mnemonic}: imm needs an integer value")
        return reference


# {"責務": "項目の中のlocal_label参照名を列挙する", "処理": ["辞書とリストを再帰的に走査し、kindがlocal_labelの名前を集める"], "引数": ["node: 項目・参照の値"], "戻り値": ["参照名のリスト"], "副作用": [], "エラー": []}
def _local_label_names(node) -> list[str]:
    if isinstance(node, dict):
        names = [node["name"]] if node.get("kind") == "local_label" else []
        for value in node.values():
            names.extend(_local_label_names(value))
        return names
    if isinstance(node, list):
        names = []
        for value in node:
            names.extend(_local_label_names(value))
        return names
    return []
