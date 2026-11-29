"""対応表v2(JSON)を読み、Core v1の定義と資源に照合して検査済みの対応表を返す。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from ..instruction_set import InstructionSet
from .predicates import IMMEDIATE_KINDS, REGISTER_KINDS, PredicateEvaluator
from .resources import ResourceMap

SCHEMA_VERSION = 2
_TOP_KEYS = {"schema_version", "core_profile", "registry_schema_version", "target", "resources", "mappings"}
_REF_KINDS = {"core_reg", "core_imm", "core_label", "target_reg", "scratch", "imm"}


# {"責務": "検査済みの対応表を保持する", "フィールド": ["target: architectureとprofile", "resources: ResourceMap", "variants: Core命令のmnemonicから、検査済みのvariantの列"], "副作用": [], "エラー": [], "補足": "variantは{checked: 述語, sequence or unsupported}の形"}
@dataclass(frozen=True)
class TargetMapping:
    target: dict
    resources: ResourceMap
    variants: dict


# {"責務": "対応表v2を読み込み、Core v1定義と資源に照らして検査する", "処理": ["JSONを読む", "形・版・registry版を検査", "資源表を作る", "各mappingのvariantを命令定義と照合", "検査済みのTargetMappingを返す"], "フィールド": ["_definitions: Core v1命令定義(mnemonicから項目)"], "副作用": ["ファイルを読む(パス指定時)"], "エラー": ["不正な表はValueError(TranslationErrorを含む)"]}
class TargetMappingLoader:
    # {"責務": "loaderを初期化する", "処理": ["Core v1定義を取得"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
    def __init__(self) -> None:
        self._definitions = InstructionSet().core_v1_definitions()
        self._mapping_ids = {
            entry["target_mapping_id"]: name for name, entry in self._definitions.items()
        }

    # {"責務": "ファイルから対応表を読んで検査する", "処理": ["JSONを読む", "load_dictへ渡す"], "引数": ["path: 対応表JSONのパス"], "戻り値": ["TargetMapping"], "副作用": ["ファイルを読む"], "エラー": ["読込み・検査の失敗でValueError"]}
    def load(self, path: Path) -> TargetMapping:
        try:
            value = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"cannot read target mapping: {exc}") from exc
        return self.load_dict(value)

    # {"責務": "対応表のdictを検査する", "処理": ["トップレベルの鍵と版を検査", "資源表を作る", "mappingごとにvariantを検査"], "引数": ["value: 対応表のdict"], "戻り値": ["TargetMapping"], "副作用": [], "エラー": ["不正でValueError"]}
    def load_dict(self, value) -> TargetMapping:
        if not isinstance(value, dict) or set(value) != _TOP_KEYS:
            raise ValueError("target mapping must contain exactly: " + ", ".join(sorted(_TOP_KEYS)))
        if value["schema_version"] != SCHEMA_VERSION:
            raise ValueError("unsupported target mapping schema_version")
        if value["core_profile"] != {"name": "Assam Core", "version": "1"}:
            raise ValueError("target mapping core_profile must identify Assam Core v1")
        if value["registry_schema_version"] != 3:
            raise ValueError("target mapping must reference registry schema 3")
        target = value["target"]
        if not isinstance(target, dict) or set(target) != {"architecture", "profile"} or not all(
            isinstance(target[key], str) and target[key] for key in target
        ):
            raise ValueError("target must contain non-empty architecture and profile")
        resources = self._resources(value["resources"])
        variants: dict[str, list] = {}
        if not isinstance(value["mappings"], list):
            raise ValueError("mappings must be a list")
        for mapping in value["mappings"]:
            mnemonic = self._mnemonic(mapping)
            if mnemonic in variants:
                raise ValueError(f"duplicate mapping for {mnemonic}")
            variants[mnemonic] = [self._variant(mnemonic, item, resources) for item in mapping["variants"]]
        return TargetMapping(target, resources, variants)

    # {"責務": "資源表の形を検査して作る", "処理": ["鍵を検査", "ResourceMapを作る"], "引数": ["value: resourcesのdict"], "戻り値": ["ResourceMap"], "副作用": [], "エラー": ["不正でValueError"]}
    @staticmethod
    def _resources(value) -> ResourceMap:
        allowed = {"scratch", "reserved", "register_map", "zero"}
        if not isinstance(value, dict) or not set(value) <= allowed or not {"scratch", "reserved", "register_map"} <= set(value):
            raise ValueError("resources must contain scratch, reserved, register_map and optionally zero")
        zero = value.get("zero")
        if zero is not None and not isinstance(zero, str):
            raise ValueError("resources.zero must be a string")
        return ResourceMap(value["register_map"], value["scratch"], value["reserved"], zero)

    # {"責務": "mappingのtarget_mapping_idからCore命令名を得る", "処理": ["形式を検査", "Core v1のidに含まれるか確認", "鍵を検査"], "引数": ["mapping: mappingのdict"], "戻り値": ["Core命令名"], "副作用": [], "エラー": ["不正でValueError"]}
    def _mnemonic(self, mapping) -> str:
        if not isinstance(mapping, dict) or set(mapping) != {"target_mapping_id", "variants"}:
            raise ValueError("mapping must contain target_mapping_id and variants")
        mapping_id = mapping["target_mapping_id"]
        if mapping_id not in self._mapping_ids:
            raise ValueError(f"unknown Core target_mapping_id: {mapping_id!r}")
        if not isinstance(mapping["variants"], list) or not mapping["variants"]:
            raise ValueError(f"{mapping_id}: variants must be a non-empty list")
        return self._mapping_ids[mapping_id]

    # {"責務": "1つのvariant(when・sequenceかunsupported)を命令定義と照合して検査する", "処理": ["鍵を検査", "述語を検査", "unsupportedなら理由だけを検査", "sequenceの各項目を検査"], "引数": ["mnemonic: Core命令名", "item: variantのdict", "resources: 資源表"], "戻り値": ["検査済みvariant dict"], "副作用": [], "エラー": ["不正でValueError"]}
    def _variant(self, mnemonic: str, item, resources: ResourceMap) -> dict:
        kinds = [operand["kind"] for operand in self._definitions[mnemonic]["operands"]]
        if not isinstance(item, dict) or "when" not in item:
            raise ValueError(f"{mnemonic}: variant must contain when")
        checked = PredicateEvaluator.check_declaration(item["when"], kinds, mnemonic)
        if "unsupported" in item:
            if set(item) != {"when", "unsupported"} or not isinstance(item["unsupported"], str) or not item["unsupported"]:
                raise ValueError(f"{mnemonic}: unsupported variant must have a non-empty reason only")
            return {"checked": checked, "unsupported": item["unsupported"]}
        if set(item) != {"when", "sequence"} or not isinstance(item["sequence"], list) or not item["sequence"]:
            raise ValueError(f"{mnemonic}: variant needs a non-empty sequence or an unsupported reason")
        sequence = [self._step(mnemonic, step, kinds, resources) for step in item["sequence"]]
        return {"checked": checked, "sequence": sequence}

    # {"責務": "sequenceの1項目(命令またはabi_helper)を検査する", "処理": ["abi_helperは即値参照のみ", "命令はopcodeとoperand参照を検査"], "引数": ["mnemonic: Core命令名", "step: 項目のdict", "kinds: Core operand種別の列", "resources: 資源表"], "戻り値": ["検査済みの項目dict"], "副作用": [], "エラー": ["不正でValueError"]}
    def _step(self, mnemonic: str, step, kinds, resources: ResourceMap) -> dict:
        if not isinstance(step, dict):
            raise ValueError(f"{mnemonic}: sequence item must be an object")
        if set(step) == {"abi_helper"}:
            reference = self._reference(mnemonic, step["abi_helper"], kinds, resources)
            if reference["kind"] != "core_imm":
                raise ValueError(f"{mnemonic}: abi_helper must refer to an immediate Core operand")
            return {"abi_helper": reference}
        if set(step) != {"opcode", "operands"} or not isinstance(step["opcode"], str) or not step["opcode"]:
            raise ValueError(f"{mnemonic}: sequence item needs opcode and operands")
        if not isinstance(step["operands"], list):
            raise ValueError(f"{mnemonic}: operands must be a list")
        return {"opcode": step["opcode"], "operands": [
            self._reference(mnemonic, operand, kinds, resources) for operand in step["operands"]
        ]}

    # {"責務": "operand参照を検査する", "処理": ["参照種別の鍵を検査", "Core operandの位置と種別の整合を検査", "target_regは宣言済みか検査", "scratchの範囲を検査"], "引数": ["mnemonic: Core命令名", "reference: 参照のdict", "kinds: Core operand種別の列", "resources: 資源表"], "戻り値": ["検査済みの参照dict"], "副作用": [], "エラー": ["不正でValueError"]}
    def _reference(self, mnemonic: str, reference, kinds, resources: ResourceMap) -> dict:
        if not isinstance(reference, dict) or reference.get("kind") not in _REF_KINDS:
            raise ValueError(f"{mnemonic}: unknown operand reference")
        kind = reference["kind"]
        if kind in {"core_reg", "core_imm", "core_label"}:
            if set(reference) != {"kind", "index"} or type(reference["index"]) is not int:
                raise ValueError(f"{mnemonic}: {kind} needs an integer index")
            position = reference["index"]
            if not 0 <= position < len(kinds):
                raise ValueError(f"{mnemonic}: Core operand index {position} is out of range")
            expected = {"core_reg": REGISTER_KINDS, "core_imm": IMMEDIATE_KINDS, "core_label": {"symbol"}}[kind]
            if kinds[position] not in expected:
                raise ValueError(f"{mnemonic}: {kind} does not match operand kind {kinds[position]!r}")
            return reference
        if kind == "target_reg":
            if set(reference) != {"kind", "name"} or not isinstance(reference["name"], str):
                raise ValueError(f"{mnemonic}: target_reg needs a name")
            if not resources.declares(reference["name"]):
                raise ValueError(f"{mnemonic}: target register {reference['name']!r} is not declared")
            return reference
        if kind == "scratch":
            if set(reference) != {"kind", "index"} or type(reference["index"]) is not int:
                raise ValueError(f"{mnemonic}: scratch needs an integer index")
            if not 0 <= reference["index"] < len(resources.scratch):
                raise ValueError(f"{mnemonic}: scratch index is out of range")
            return reference
        if set(reference) != {"kind", "value"} or type(reference["value"]) is not int:
            raise ValueError(f"{mnemonic}: imm needs an integer value")
        return reference
