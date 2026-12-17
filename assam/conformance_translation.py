"""translationケース(対応表の記号的な展開結果、L3 golden)を読み、展開して期待と比較する。

設計: doc/jp/設計/L4検証の強化.md §6。実行の等価性(L4)は扱わない。
"""

from __future__ import annotations

import json
from pathlib import Path

from .core_parser import CoreParser
from .translator.expanded import FrameSlot
from .translator.expander import MappingExpander
from .translator.mapping_loader import TargetMappingLoader
from .translator.translation_error import TranslationError
from .translator.unsupported_error import UnsupportedCoreInstruction

TRANSLATION_SCHEMA = "assam.conformance.translation.v1"
TRANSLATION_CATEGORY = "translation"
# 綴り違いが黙って無視されないよう、既知のキーだけを許す(conformance-translation-v1.schema.jsonと同じ)
CASE_KEYS = frozenset(
    "schema id category description target source helpers expected".split()
)
REQUIRED_KEYS = ("schema", "id", "category", "target", "source", "expected")
HELPER_MAX = 4294967295
ROOT = Path(__file__).resolve().parents[1]
TARGETS_DIR = ROOT / "examples" / "targets"


# {"責務": "target(リポジトリルート基準)を解決し、出荷表の置き場に限定して返す", "処理": ["ルート基準で解決する", "examples/targets直下の*.mapping.jsonで実在するファイルか確かめる"], "引数": ["path: 診断用のケースパス", "target: ケースのtarget文字列"], "戻り値": ["解決済みの対応表パス"], "副作用": [], "エラー": ["範囲外・不在はValueError"]}
def _resolve_target(path: Path, target: str) -> Path:
    resolved = (ROOT / target).resolve()
    if resolved.parent != TARGETS_DIR.resolve() or not resolved.name.endswith(
        ".mapping.json"
    ):
        raise ValueError(f"{path}: target must be examples/targets/*.mapping.json")
    if not resolved.is_file():
        raise ValueError(f"{path}: target not found: {target}")
    return resolved


# {"責務": "ケースdictの構造を検査する", "処理": ["キーと型を検査", "idをファイル名と照合", "helpers・targetを検査"], "引数": ["path: ケースのパス", "data: 読込み済みのdict"], "戻り値": [], "副作用": [], "エラー": ["不正でValueError"]}
def _check_case(path: Path, data) -> None:
    def fail(message: str):
        raise ValueError(f"{path}: {message}")

    if not isinstance(data, dict):
        fail("case must be an object")
    unknown = set(data) - CASE_KEYS
    if unknown:
        fail(f"unknown case keys: {sorted(unknown)}")
    for key in REQUIRED_KEYS:
        if key not in data:
            fail(f"missing key: {key}")
    if data["schema"] != TRANSLATION_SCHEMA:
        fail(f"schema must be {TRANSLATION_SCHEMA}")
    if data["category"] != TRANSLATION_CATEGORY:
        fail(f"category must be {TRANSLATION_CATEGORY}")
    if not isinstance(data["id"], str) or data["id"] != path.stem:
        fail("id must equal the file name without extension")
    if "description" in data and not isinstance(data["description"], str):
        fail("description must be a string")
    if not isinstance(data["target"], str):
        fail("target must be a string")
    source = data["source"]
    if (
        not isinstance(source, dict)
        or set(source) != {"text"}
        or not isinstance(source["text"], str)
    ):
        fail("source must be an object with only a string 'text'")
    if "helpers" in data:
        helpers = data["helpers"]
        if not isinstance(helpers, list):
            fail("helpers must be a list")
        # 先に型・範囲を検査する(重複判定は整数だけに対して行う)
        for number in helpers:
            if type(number) is not int or not 0 <= number <= HELPER_MAX:
                fail(f"helpers must be a list of integers in 0..{HELPER_MAX}")
        if len(set(helpers)) != len(helpers):
            fail("helpers must be a list of unique integers")
    if not isinstance(data["expected"], dict):
        fail("expected must be an object")
    _resolve_target(path, data["target"])


# {"責務": "translationケースのファイルを読んで検査する", "処理": ["JSONを読む", "構造を検査する"], "引数": ["path: ケースJSONのパス"], "戻り値": ["検査済みのケースdict"], "副作用": ["ファイルを読む"], "エラー": ["読込み失敗・構造不正でValueError"]}
def load_case(path: Path) -> dict:
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"{path}: cannot read case: {exc}") from exc
    _check_case(path, data)
    return data


# {"責務": "展開後のoperandをJSON値へ直す", "処理": ["strとint(boolを除く)はそのまま", "FrameSlotは{frame, offset}にする", "他の型は拒否する"], "引数": ["value: ExpandedInstructionのoperand"], "戻り値": ["JSON値"], "副作用": [], "エラー": ["未知の型でTypeError(黙ってstr化しない)"]}
def _operand_json(value):
    if isinstance(value, FrameSlot):
        return {"frame": value.base, "offset": value.offset}
    if isinstance(value, str) or (type(value) is int):
        return value
    raise TypeError(f"unsupported operand type: {type(value).__name__}")


# {"責務": "ケースのsourceを対応表で展開し、期待と同じ形の観測を返す", "処理": ["対応表とCoreを読む", "展開して命令列を作る", "例外は種別・位置・命令名だけの観測にする"], "引数": ["data: 検査済みのケースdict"], "戻り値": ["観測dict(status=expanded または error)"], "副作用": ["対応表を読む"], "エラー": ["未知のoperand型はTypeError"]}
def expand_case(data: dict) -> dict:
    path = Path(data["id"])
    mapping = TargetMappingLoader().load(_resolve_target(path, data["target"]))
    try:
        program = CoreParser().parse(data["source"]["text"])
        expanded = MappingExpander(mapping, helpers=data.get("helpers") or ()).expand(
            program
        )
    except UnsupportedCoreInstruction as exc:
        return {
            "status": "error",
            "kind": "unsupported",
            "source_index": exc.index,
            "opcode": exc.opcode,
        }
    except TranslationError as exc:
        # 基底のTranslationErrorは位置と命令名を持たないため、属性がある時だけ添える
        result = {"status": "error", "kind": "translation_error"}
        if hasattr(exc, "index"):
            result["source_index"] = exc.index
        if hasattr(exc, "opcode"):
            result["opcode"] = exc.opcode
        return result
    except ValueError:
        return {"status": "error", "kind": "invalid_program"}
    return {
        "status": "expanded",
        "instructions": [
            {
                "opcode": item.opcode,
                "operands": [_operand_json(value) for value in item.operands],
                "source_index": item.source_index,
            }
            for item in expanded
        ],
    }


# {"責務": "期待と実際をJSON表現で比べる", "処理": ["sort_keys付きでdumpして比べる(1とTrueを区別する)"], "引数": ["expected: 期待", "actual: 実際"], "戻り値": ["一致ならTrue"], "副作用": [], "エラー": []}
def _same(expected, actual) -> bool:
    return json.dumps(expected, sort_keys=True) == json.dumps(actual, sort_keys=True)


# {"責務": "translationケースのディレクトリを実行して報告を返す", "処理": ["*.jsonを名前順に読む", "各ケースを展開して期待と比べる", "updateなら失敗ケースだけ期待を実際で書き換える"], "引数": ["cases_dir: ケースのディレクトリ", "update: Trueなら失敗したケースのexpectedを書き換える"], "戻り値": ["報告dict(total/passed/failed/updated/results。書換えたケースのstatusはupdated)"], "副作用": ["update=Trueのときだけケースファイルを書く"], "エラー": ["0件・構造不正はValueError"]}
def run_translation_dir(cases_dir: Path, update: bool = False) -> dict:
    paths = sorted(Path(cases_dir).glob("*.json"))
    # 何も検査せずに成功と報告しない(PRO-45)
    if not paths:
        raise ValueError(f"no translation cases in {cases_dir}")
    results = []
    for path in paths:
        data = load_case(path)
        actual = expand_case(data)
        status = "passed" if _same(data["expected"], actual) else "failed"
        if status == "failed" and update:
            status = "updated"
            data["expected"] = actual
            path.write_text(
                json.dumps(data, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        results.append(
            {
                "id": data["id"],
                "status": status,
                "expected": data["expected"],
                "actual": actual,
            }
        )
    count = lambda name: sum(1 for item in results if item["status"] == name)  # noqa: E731
    return {
        "total": len(results),
        "passed": count("passed"),
        "failed": count("failed"),
        "updated": count("updated"),
        "results": results,
    }
