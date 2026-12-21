"""観測（conformanceケースの execution の expect、またはCoreVMの観測dict）の形を検査する。

使い方: python tools/check_observation_schema.py [ケースのディレクトリ]
既定のディレクトリは examples/conformance/cases。
検査の根拠は設計書（Core意味論 §3・レジストリとconformance §3.1）で、次の点。
1. statusは halted・trapped・limit のどれか。
2. trapは status が trapped の時だけあり、kindと追加項目の型が trap 表どおり。
3. Core（profile core）は status・registers（32個の10進文字列）・memory_sha256（64桁の小文字16進）が必須。
4. Full（profile full）は status が必須。registers（名前→値）・memory（番地→値）・memory_sha256は書いた項目だけ検査する。
5. 未知のキーは拒否する。parse の expect は観測ではないので検査しない。
出力は問題ごとに "FAIL <file> <message>"。全件OKなら "ok cases=N"。
問題があれば終了コード1、なければ0。
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

DEFAULT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CASES = DEFAULT_ROOT / "examples" / "conformance" / "cases"

U64_MAX = 2**64 - 1
REGISTER_COUNT = 32
STATUSES = ("halted", "trapped", "limit")
CORE_KEYS = frozenset({"status", "trap", "registers", "memory_sha256"})
FULL_KEYS = frozenset({"status", "trap", "registers", "memory", "memory_sha256"})
CORE_REQUIRED = frozenset({"status", "registers", "memory_sha256"})
# trap表（Core意味論 §3）。値は追加項目の型名。pcは全kindが持つ。
TRAP_FIELDS = {
    "div_by_zero": {"pc": "int"},
    "memory_out_of_range": {"pc": "int", "address": "u64str", "width": "int"},
    "invalid_jump_target": {"pc": "int", "target": "u64str"},
    "unknown_helper": {"pc": "int", "id": "int"},
    "explicit": {"pc": "int", "code": "int"},
}
DECIMAL_U64 = re.compile(r"0|[1-9][0-9]*")
SHA256_HEX = re.compile(r"[0-9a-f]{64}")


# {"責務": "整数（bool以外）かを判定する", "処理": ["型を見る", "boolを除く"], "引数": ["value: 判定する値"], "戻り値": ["整数ならTrue"], "副作用": [], "エラー": []}
def _is_int(value: Any) -> bool:
    return type(value) is int


# {"責務": "u64の範囲の整数か、u64の10進文字列かを判定する", "処理": ["整数なら範囲を見る", "文字列なら10進表記と範囲を見る"], "引数": ["value: 判定する値"], "戻り値": ["u64として妥当ならTrue"], "副作用": [], "エラー": []}
def _is_u64_value(value: Any) -> bool:
    if _is_int(value):
        return 0 <= value <= U64_MAX
    if isinstance(value, str) and DECIMAL_U64.fullmatch(value):
        return int(value) <= U64_MAX
    return False


# {"責務": "trapの形（kindと追加項目）を検査する", "処理": ["kindが既知か見る", "追加項目の過不足と型を見る"], "引数": ["trap: 観測のtrap値"], "戻り値": ["問題の文字列の一覧"], "副作用": [], "エラー": []}
def _check_trap(trap: Any) -> list[str]:
    if not isinstance(trap, dict):
        return ["trap must be an object"]
    kind = trap.get("kind")
    if kind not in TRAP_FIELDS:
        return [f"trap.kind must be one of {sorted(TRAP_FIELDS)}"]
    problems: list[str] = []
    fields = TRAP_FIELDS[kind]
    expected_keys = set(fields) | {"kind"}
    if set(trap) != expected_keys:
        problems.append(f"trap of kind {kind} needs exactly {sorted(expected_keys)}")
    for name, kind_of_value in fields.items():
        if name not in trap:
            continue
        value = trap[name]
        if kind_of_value == "int":
            ok = _is_int(value) and value >= 0
        elif kind_of_value == "u64str":
            ok = isinstance(value, str) and _is_u64_value(value)
        else:
            ok = False
        if not ok:
            problems.append(f"trap.{name} has the wrong type or range")
    return problems


# {"責務": "registersの形を検査する（Coreは32個の10進文字列の配列、Fullは名前→値の表）", "処理": ["profileで形を分ける", "値の型と範囲を見る（Fullの文字列は任意）"], "引数": ["registers: 観測のregisters", "profile: core または full"], "戻り値": ["問題の文字列の一覧"], "副作用": [], "エラー": []}
def _check_registers(registers: Any, profile: str) -> list[str]:
    if profile == "core":
        if not isinstance(registers, list) or len(registers) != REGISTER_COUNT:
            return [f"registers must be an array of {REGISTER_COUNT} items"]
        if not all(isinstance(v, str) and _is_u64_value(v) for v in registers):
            return ["registers items must be u64 decimal strings"]
        return []
    if not isinstance(registers, dict):
        return ["registers must be an object for full"]
    if not all(isinstance(name, str) and name for name in registers):
        return ["registers names must be non-empty strings"]
    # Fullの値は、u64の整数か、任意の文字列（文字列はJSONの文字列としてそのまま比べる）。
    if not all(
        isinstance(v, str) or (_is_int(v) and _is_u64_value(v))
        for v in registers.values()
    ):
        return ["registers values must be u64 integers or strings"]
    return []


# {"責務": "memoryの形（番地→値の表）を検査する", "処理": ["番地が10進のu64か見る", "値が1バイトか見る"], "引数": ["memory: 観測のmemory"], "戻り値": ["問題の文字列の一覧"], "副作用": [], "エラー": []}
def _check_memory(memory: Any) -> list[str]:
    if not isinstance(memory, dict):
        return ["memory must be an object"]
    for address, value in memory.items():
        if not (isinstance(address, str) and DECIMAL_U64.fullmatch(address)):
            return ["memory keys must be decimal address strings"]
        if not (_is_int(value) and 0 <= value <= 255):
            return ["memory values must be bytes (0..255)"]
    return []


# {"責務": "1件の実行観測（expect または CoreVM の結果dict）の形を検査する", "処理": ["キーの過不足を見る", "statusとtrapの対応を見る", "registers・memory・memory_sha256の形を見る"], "引数": ["observation: 観測のdict", "profile: core または full（既定 core）"], "戻り値": ["問題の文字列の一覧（空なら妥当）"], "副作用": [], "エラー": ["例外は投げず問題として返す"]}
def check_observation(observation: Any, profile: str = "core") -> list[str]:
    if profile not in ("core", "full"):
        return [f"profile must be core or full, not {profile!r}"]
    if not isinstance(observation, dict):
        return ["observation must be an object"]
    allowed = CORE_KEYS if profile == "core" else FULL_KEYS
    problems: list[str] = []
    unknown = set(observation) - allowed
    if unknown:
        problems.append(f"unknown observation keys: {sorted(unknown)}")
    required = CORE_REQUIRED if profile == "core" else {"status"}
    missing = required - set(observation)
    if missing:
        problems.append(f"missing observation keys: {sorted(missing)}")
    status = observation.get("status")
    if "status" in observation and status not in STATUSES:
        problems.append(f"status must be one of {STATUSES}")
    if status == "trapped" and "trap" not in observation:
        problems.append("trapped observation needs trap")
    if status != "trapped" and "trap" in observation:
        problems.append("trap is allowed only when status is trapped")
    if "trap" in observation:
        problems.extend(_check_trap(observation["trap"]))
    if "registers" in observation:
        problems.extend(_check_registers(observation["registers"], profile))
    if "memory" in observation:
        problems.extend(_check_memory(observation["memory"]))
    if "memory_sha256" in observation:
        sha = observation["memory_sha256"]
        if not (isinstance(sha, str) and SHA256_HEX.fullmatch(sha)):
            problems.append("memory_sha256 must be 64 lowercase hex digits")
    return problems


# {"責務": "1つのケースファイルの観測を検査する（executionだけ。parseは観測ではないので対象外）", "処理": ["JSONを読む", "categoryがexecutionなら観測を検査する"], "引数": ["path: ケースのJSONのパス"], "戻り値": ["(検査したか, 問題の文字列の一覧)の組"], "副作用": ["ファイルを読む"], "エラー": ["読めない・JSONでないものは問題として返す"]}
def check_case_file(path: Path) -> tuple[bool, list[str]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return True, [f"cannot read case: {exc}"]
    if not isinstance(data, dict):
        return True, ["case must be an object"]
    if data.get("category") != "execution":
        return False, []
    profile = (data.get("profile") or {}).get("name")
    return True, check_observation(data.get("expect"), profile)


# {"責務": "ケースのディレクトリ全体の観測を検査し、結果を標準出力に出す", "処理": ["*.jsonを名前順に調べる", "問題ごとに FAIL 行を出す", "全件OKなら ok cases=N を出す"], "引数": ["argv: 引数の一覧（先頭の1つがケースのディレクトリ、省略時は既定）"], "戻り値": ["終了コード（問題なし0、あり1）"], "副作用": ["標準出力に書く", "ファイルを読む"], "エラー": ["ケースが1件もなければ FAIL を出す"]}
def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    cases_dir = Path(args[0]) if args else DEFAULT_CASES
    paths = sorted(cases_dir.glob("*.json"))
    if not paths:
        print(f"FAIL {cases_dir} no conformance cases")
        return 1
    failed = False
    for path in paths:
        _, problems = check_case_file(path)
        for message in problems:
            print(f"FAIL {path.name} {message}")
            failed = True
    if failed:
        return 1
    print(f"ok cases={len(paths)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
