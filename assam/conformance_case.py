"""conformanceケース(1ファイル=1 JSON)の読込みと構造検査。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CASE_SCHEMA_VERSION = 1
CATEGORIES = ("parse", "execution")
PROFILES = ("core", "full")
# 観測のstatus(CoreとFullで共通)
EXECUTION_STATUSES = ("halted", "trapped", "limit")
# 綴り違いが黙って無視されないよう、既知のキーだけを許す(conformance-case-v1.schema.jsonと同じ)
CASE_KEYS = frozenset(
    "schema_version id category profile description source environment expect".split()
)
ENVIRONMENT_KEYS = frozenset("memory_bytes memory_segments max_steps helpers".split())
# expectに書けるキーと値の型(値の検査はcategory別の必須条件と別に行う)
PARSE_TYPES = {"accepted": bool, "canonical": str, "diagnostics": list}
EXECUTION_TYPES = {
    "status": str,
    "trap": dict,
    "registers": (list, dict),
    "memory": dict,
    "memory_sha256": str,
}


# {"責務": "1件のconformanceケースを保持し、構造を検査する", "フィールド": ["path: 読み込んだファイル", "data: 検査済みのケースdict", "id/category/profile: 基本項目"], "副作用": [], "エラー": ["構造不正でValueError"]}
@dataclass(frozen=True)
class ConformanceCase:
    path: Path
    data: dict[str, Any]

    # {"責務": "ケースファイルを読んで検査する", "処理": ["JSON読込み", "必須キーと型を検査", "categoryごとの期待値形式を検査"], "引数": ["path: ケースJSONのパス"], "戻り値": ["ConformanceCase"], "副作用": ["ファイルを読む"], "エラー": ["読込み失敗・構造不正でValueError"]}
    @classmethod
    def load(cls, path: Path) -> "ConformanceCase":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"{path}: cannot read case: {exc}") from exc
        cls._check(path, data)
        return cls(path, data)

    @property
    def id(self) -> str:
        return self.data["id"]

    @property
    def category(self) -> str:
        return self.data["category"]

    @property
    def profile(self) -> str:
        return self.data["profile"]["name"]

    # {"責務": "ケースdictの構造を検査する", "処理": ["schema_version・id・category・profile・source・environmentを検査", "environment.helpersはCore実行ケースに限って検査", "未知のキーを拒否", "expectのcategory別形式を検査"], "引数": ["path: 診断用のパス", "data: ケースdict"], "戻り値": [], "副作用": [], "エラー": ["不正でValueError"]}
    @staticmethod
    def _check(path: Path, data: Any) -> None:
        def fail(message: str):
            raise ValueError(f"{path}: {message}")

        if not isinstance(data, dict):
            fail("case must be an object")
        unknown = set(data) - CASE_KEYS
        if unknown:
            fail(f"unknown case keys: {sorted(unknown)}")
        version = data.get("schema_version")
        if type(version) is not int or version != CASE_SCHEMA_VERSION:
            fail("unsupported schema_version")
        if not isinstance(data.get("id"), str) or not data["id"]:
            fail("id must be a non-empty string")
        if data.get("category") not in CATEGORIES:
            fail(f"category must be one of {CATEGORIES}")
        profile = data.get("profile")
        if not isinstance(profile, dict) or profile.get("name") not in PROFILES:
            fail(f"profile.name must be one of {PROFILES}")
        allowed = {"name", "version"} if profile["name"] == "core" else {"name"}
        if set(profile) - allowed or profile.get("version", "1") != "1":
            fail("profile accepts only name, and version '1' for core")
        if not isinstance(data.get("description", ""), str):
            fail("description must be a string")
        if data["category"] == "parse" and profile["name"] != "core":
            fail("parse cases are Core v1 cases")
        source = data.get("source")
        if (
            not isinstance(source, dict)
            or set(source) != {"text"}
            or not isinstance(source["text"], str)
        ):
            fail("source must be an object with only a text string")
        environment = data.get("environment", {})
        if not isinstance(environment, dict) or set(environment) - ENVIRONMENT_KEYS:
            fail(f"environment accepts only {sorted(ENVIRONMENT_KEYS)}")
        for key in ("memory_bytes", "max_steps"):
            value = environment.get(key, 0)
            if type(value) is not int or value < 0:
                fail(f"environment.{key} must be a non-negative integer")
        if not isinstance(environment.get("memory_segments", []), list):
            fail("environment.memory_segments must be an array")
        if "helpers" in environment:
            # helperはCore v1の実行だけが使える(parseや、Fullへはまだ渡せない)
            if not (data["category"] == "execution" and profile["name"] == "core"):
                fail("environment.helpers is allowed only for Core execution cases")
            helpers = environment["helpers"]
            if (
                not isinstance(helpers, list)
                or not all(type(n) is int and 0 <= n <= 4294967295 for n in helpers)
                or len(set(helpers)) != len(helpers)
            ):
                fail(
                    "environment.helpers must be an array of unique integers in [0, 2^32-1]"
                )
        expect = data.get("expect")
        if not isinstance(expect, dict):
            fail("expect must be an object")
        types = PARSE_TYPES if data["category"] == "parse" else EXECUTION_TYPES
        if set(expect) - set(types):
            fail(f"expect accepts only {sorted(types)}")
        for key, value in expect.items():
            if not isinstance(value, types[key]):
                fail(f"expect.{key} has the wrong type")
        if data["category"] == "parse":
            if "accepted" not in expect:
                fail("parse expect.accepted must be a boolean")
            if expect["accepted"] and not isinstance(expect.get("canonical"), str):
                fail("accepted parse case needs expect.canonical")
            if not expect["accepted"] and not isinstance(
                expect.get("diagnostics"), list
            ):
                fail("rejected parse case needs expect.diagnostics")
        else:
            if expect.get("status") not in EXECUTION_STATUSES:
                fail(f"execution expect.status must be one of {EXECUTION_STATUSES}")
