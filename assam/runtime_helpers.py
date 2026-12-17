"""ランタイムhelperの登録表(機械可読JSON)の読込み・検証と、試験用helperの純粋な参照実装。

設計: doc/jp/設計/ランタイムhelper契約.md §2・§3・§4・§6。
helperはtrapせず、statusを返す。メモリは全検査の後にだけ書く。
"""

from __future__ import annotations

import functools
import json
import re
from pathlib import Path

REGISTRY_PATH = Path(__file__).with_name("data") / "runtime_helper_registry.json"
REGISTRY_SCHEMA_VERSION = 1
# 試験用の予約範囲(製品用の登録には使わない)
RESERVED_TEST_RANGE = (0xFFFF0000, 0xFFFFFFFF)
MODULO = 2**64
NUMBER_LIMIT = 2**32
ADD_CARRY = 0xFFFF0001
COPY_CHECKED = 0xFFFF0002
COPY_MAX_LENGTH = 256
# copy_checkedのstatus(§6 H-2)
STATUS_OK = 0
STATUS_TOO_LONG = 1
STATUS_OUT_OF_RANGE = 2
STATUS_OVERLAP = 3
_REGISTER = re.compile(r"^r(?:[0-9]|[12][0-9]|3[01])$")
_ENTRY_KEYS = frozenset(
    "number name version arguments results clobber memory status status_register status_note".split()
)
_IO_KEYS = frozenset({"register", "meaning"})


# {"責務": "1つの値を検証して、正しい型の整数か判定する", "処理": ["型がintか確かめ(boolを除外)", "範囲[0, 2^32-1]を確かめる"], "引数": ["value: 検査する値", "label: 診断に使う名前"], "戻り値": [], "副作用": [], "エラー": ["不正でValueError"]}
def _check_number(value, label: str) -> None:
    if type(value) is not int or not 0 <= value < NUMBER_LIMIT:
        raise ValueError(f"{label} must be an integer in [0, 2^32-1]")


# {"責務": "登録表の1エントリの形式を検査する", "処理": ["キー集合を照合", "register・meaningの形式を検査", "clobberがr1・r2の部分集合か検査", "statusとstatus_registerの整合を検査"], "引数": ["entry: 登録表の1要素"], "戻り値": ["番号"], "副作用": [], "エラー": ["不正でValueError"]}
def _check_entry(entry) -> int:
    if not isinstance(entry, dict) or set(entry) != _ENTRY_KEYS:
        raise ValueError(f"helper entry must have exactly {sorted(_ENTRY_KEYS)}")
    number = entry["number"]
    _check_number(number, "helper number")
    if not isinstance(entry["name"], str) or not entry["name"]:
        raise ValueError(f"helper {number}: name must be a non-empty string")
    if type(entry["version"]) is not int or entry["version"] != 1:
        raise ValueError(f"helper {number}: version must be 1")
    for key in ("arguments", "results"):
        items = entry[key]
        if not isinstance(items, list):
            raise ValueError(f"helper {number}: {key} must be an array")
        for item in items:
            if not isinstance(item, dict) or set(item) != _IO_KEYS:
                raise ValueError(
                    f"helper {number}: {key} items need register and meaning"
                )
            if not isinstance(item["register"], str) or not _REGISTER.match(
                item["register"]
            ):
                raise ValueError(f"helper {number}: bad register in {key}")
            if not isinstance(item["meaning"], str):
                raise ValueError(f"helper {number}: meaning must be a string")
    clobber = entry["clobber"]
    if not isinstance(clobber, list) or not all(isinstance(x, str) for x in clobber):
        raise ValueError(f"helper {number}: clobber must be an array of strings")
    if not set(clobber) <= {"r1", "r2"}:
        raise ValueError(f"helper {number}: clobber must be a subset of r1, r2")
    memory = entry["memory"]
    if (
        not isinstance(memory, dict)
        or set(memory) != {"reads", "writes"}
        or not all(isinstance(v, str) and v for v in memory.values())
    ):
        raise ValueError(f"helper {number}: memory needs non-empty reads and writes")
    status = entry["status"]
    if not isinstance(status, list):
        raise ValueError(f"helper {number}: status must be an array")
    codes = []
    for item in status:
        if not isinstance(item, dict) or set(item) != {"code", "meaning"}:
            raise ValueError(f"helper {number}: status items need code and meaning")
        if type(item["code"]) is not int or not isinstance(item["meaning"], str):
            raise ValueError(f"helper {number}: bad status item")
        codes.append(item["code"])
    if len(set(codes)) != len(codes):
        raise ValueError(f"helper {number}: duplicate status code")
    register = entry["status_register"]
    if register is None:
        if status:
            raise ValueError(f"helper {number}: status without status_register")
    elif register != "r1" or 0 not in codes:
        raise ValueError(f"helper {number}: status_register must be r1 with code 0")
    if not isinstance(entry["status_note"], str):
        raise ValueError(f"helper {number}: status_note must be a string")
    return number


# {"責務": "登録表のdictを検証し、番号をキーにしたエントリの辞書にする", "処理": ["schema_versionを確かめる", "helpersの各エントリを検査", "番号・名前の重複を拒否", "実装済みの番号と過不足なく一致するか確かめる"], "引数": ["data: JSONを読んだdict"], "戻り値": ["番号をキーにしたエントリのdict"], "副作用": [], "エラー": ["不正でValueError"]}
def parse_registry(data) -> dict:
    if not isinstance(data, dict) or set(data) != {"schema_version", "helpers"}:
        raise ValueError("registry must have exactly schema_version and helpers")
    if (
        type(data["schema_version"]) is not int
        or data["schema_version"] != REGISTRY_SCHEMA_VERSION
    ):
        raise ValueError("unsupported registry schema_version")
    helpers = data["helpers"]
    if not isinstance(helpers, list) or not helpers:
        raise ValueError("registry helpers must be a non-empty array")
    entries: dict[int, dict] = {}
    names = set()
    for entry in helpers:
        number = _check_entry(entry)
        if number in entries or entry["name"] in names:
            raise ValueError(f"duplicate helper number or name: {number}")
        entries[number] = entry
        names.add(entry["name"])
    if set(entries) != set(_IMPLEMENTATIONS):
        raise ValueError("registry helpers do not match the implemented helpers")
    for number, entry in entries.items():
        if entry["name"] != _IMPLEMENTATIONS[number][0]:
            raise ValueError(f"helper {number}: name does not match the implementation")
    return entries


# {"責務": "登録表のJSONファイルを読んで検証する", "処理": ["ファイルを読む", "JSONとして解釈する", "parse_registryで検証する"], "引数": ["path: 登録表のパス"], "戻り値": ["番号をキーにしたエントリのdict"], "副作用": ["ファイルを読む"], "エラー": ["読込み・JSON・内容の不正でValueError"]}
def load_registry(path: Path = REGISTRY_PATH) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"{path}: cannot read registry: {exc}") from exc
    return parse_registry(data)


# {"責務": "既定の登録表を一度だけ読み、番号順のエントリを返す", "処理": ["load_registryを初回だけ呼ぶ", "結果をキャッシュする"], "引数": [], "戻り値": ["番号をキーにしたエントリのdict(読み出し専用として扱う)"], "副作用": ["初回に登録表ファイルを読む"], "エラー": ["登録表が不正ならValueError"]}
@functools.lru_cache(maxsize=1)
def registry_entries() -> dict:
    return load_registry(REGISTRY_PATH)


# {"責務": "[ea, ea+width)がメモリ内に収まるか判定する", "処理": ["width=0は常に有効(zero-payload)", "ea+widthが2^64以下かつmemory.size以下か確かめる"], "引数": ["ea: 先頭アドレス", "width: バイト数", "memory: CoreMemory(sizeを使う)"], "戻り値": ["有効ならTrue"], "副作用": [], "エラー": []}
def _in_range(ea: int, width: int, memory) -> bool:
    if width == 0:
        return True
    end = ea + width
    return end <= MODULO and end <= memory.size


# {"責務": "試験用helper assam.test.add_carryを実行する", "処理": ["r1+r2を2^64で割った余りと、桁上がりを返す"], "引数": ["args: 6つの引数レジスタの値", "memory: 未使用"], "戻り値": ["(r1, r2)"], "副作用": [], "エラー": []}
def _add_carry(args, memory) -> tuple[int, int]:
    total = args[0] + args[1]
    return total % MODULO, 1 if total >= MODULO else 0


# {"責務": "試験用helper assam.test.copy_checkedを実行する(検査してから1回で書く)", "処理": ["lenの上限を検査", "len>0なら範囲(src、dstの順)を検査", "len>0なら重なりを検査", "成功時だけsrcの内容をdstへ書く"], "引数": ["args: r1=dst、r2=src、r3=len を含む6つの値", "memory: CoreMemory(data・sizeを使う)"], "戻り値": ["(status, 0)または成功時(0, len)"], "副作用": ["成功時かつlen>0のときだけmemory.dataのdst範囲を書き換える"], "エラー": []}
def _copy_checked(args, memory) -> tuple[int, int]:
    dst, src, length = args[0], args[1], args[2]
    if length > COPY_MAX_LENGTH:
        return STATUS_TOO_LONG, 0
    if length > 0:
        if not _in_range(src, length, memory) or not _in_range(dst, length, memory):
            return STATUS_OUT_OF_RANGE, 0
        # 半開区間の交差。隣接(dst = src+len など)は重ならない
        if src < dst + length and dst < src + length:
            return STATUS_OVERLAP, 0
        # 全検査の後に1回で書く。bytes()で読み出してから代入する
        payload = bytes(memory.data[src : src + length])
        memory.data[dst : dst + length] = payload
    return STATUS_OK, length


# 実装済みhelperの番号 -> (名前, 実行関数)。登録表とは parse_registry で一致を確かめる
_IMPLEMENTATIONS = {
    ADD_CARRY: ("assam.test.add_carry", _add_carry),
    COPY_CHECKED: ("assam.test.copy_checked", _copy_checked),
}


# {"責務": "実装済みのhelper番号の集合を返す", "処理": ["実装表のキーを集める"], "引数": [], "戻り値": ["番号のfrozenset"], "副作用": [], "エラー": []}
def implemented_helper_numbers() -> frozenset:
    return frozenset(_IMPLEMENTATIONS)


# {"責務": "helper番号が実装済みか判定する", "処理": ["実装表に含まれるか確かめる"], "引数": ["number: helper番号"], "戻り値": ["実装済みならTrue"], "副作用": [], "エラー": []}
def is_implemented(number) -> bool:
    return number in _IMPLEMENTATIONS


# {"責務": "登録helper番号の列を検査し、frozensetにする(CoreVMとMappingExpanderの共通検査)", "処理": ["各要素がint(boolを除く)で[0, 2^32-1]か確かめる", "実装済みの登録表にある番号か確かめる", "重複を拒否する"], "引数": ["helpers: helper番号の反復可能な値"], "戻り値": ["番号のfrozenset"], "副作用": [], "エラー": ["不正・未実装・重複でValueError"]}
def check_helper_numbers(helpers) -> frozenset:
    numbers = list(helpers)
    for number in numbers:
        if type(number) is not int or not 0 <= number <= NUMBER_LIMIT - 1:
            raise ValueError("helpers must be integers in [0, 2^32-1]")
        if not is_implemented(number):
            raise ValueError(f"helper {number} is not an implemented registry helper")
    if len(set(numbers)) != len(numbers):
        raise ValueError("helpers must not contain duplicates")
    return frozenset(numbers)


# {"責務": "helperを1回呼び、結果の(r1, r2)を返す", "処理": ["番号が実装済みか確かめる", "引数の数と範囲を検査", "実装関数を呼ぶ"], "引数": ["number: helper番号", "args: r1〜r6の値(6つの符号なし64bit整数)", "memory: CoreMemory"], "戻り値": ["(r1, r2)"], "副作用": ["copy_checkedは成功時にmemoryを書き換える"], "エラー": ["未実装番号はKeyError、引数不正はValueError"]}
def call_helper(number: int, args, memory) -> tuple[int, int]:
    if number not in _IMPLEMENTATIONS:
        raise KeyError(f"unknown helper: {number}")
    if len(args) != 6 or any(type(v) is not int or not 0 <= v < MODULO for v in args):
        raise ValueError("helper arguments must be six unsigned 64-bit integers")
    _name, function = _IMPLEMENTATIONS[number]
    return function(list(args), memory)
