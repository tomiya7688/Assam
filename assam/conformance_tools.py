"""conformanceケース集の開発者向け操作（一覧・表示・統計・作成・差分・書き出し・重複・網羅・検査）。

純粋な関数の集まり。ファイルを読むのは load_dir と show、書くのは write_case だけ。
CLIの `assam conformance` 系コマンドがこれを呼ぶ。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .conformance_case import CASE_SCHEMA_VERSION, ConformanceCase
from .conformance_runner import ConformanceRunner
from .core_emitter import CoreEmitter
from .core_parser import CoreParser
from .core_syntax_error import CoreSyntaxError
from .core_vm import CoreVM
from .instruction_set import InstructionSet

DEFAULT_CASES = (
    Path(__file__).resolve().parents[1] / "examples" / "conformance" / "cases"
)


# {"責務": "ディレクトリのケースをすべて読む（1つでも不正なら例外）", "処理": ["*.jsonを名前順に読む", "各ケースを検査する"], "引数": ["cases_dir: ケースのディレクトリ"], "戻り値": ["ConformanceCaseの一覧"], "副作用": ["ファイルを読む"], "エラー": ["不正なケースはValueError"]}
def load_dir(cases_dir: Path = DEFAULT_CASES) -> list[ConformanceCase]:
    return [ConformanceCase.load(path) for path in sorted(cases_dir.glob("*.json"))]


# {"責務": "ケースの概要の一覧を作る（絞り込みつき）", "処理": ["分類・profileで絞る", "id順に並べる"], "引数": ["cases: ケースの一覧", "category: 分類の絞り込み（省略可）", "profile: profileの絞り込み（省略可）"], "戻り値": ["{id, category, profile, file}の一覧"], "副作用": [], "エラー": []}
def list_cases(
    cases, *, category: str | None = None, profile: str | None = None
) -> list[dict]:
    rows = [
        {"id": c.id, "category": c.category, "profile": c.profile, "file": c.path.name}
        for c in cases
        if (category is None or c.category == category)
        and (profile is None or c.profile == profile)
    ]
    return sorted(rows, key=lambda row: row["id"])


# {"責務": "idかファイル名でケースを1つ探し、中身を返す", "処理": ["ディレクトリから一致するものを探す", "見つからなければ例外"], "引数": ["cases: ケースの一覧", "key: id またはファイル名"], "戻り値": ["ケースのdict"], "副作用": [], "エラー": ["見つからなければKeyError"]}
def show(cases, key: str) -> dict:
    for case in cases:
        if case.id == key or case.path.name == key:
            return case.data
    raise KeyError(f"no conformance case named {key!r}")


# {"責務": "ケース集の統計（分類・profile・期待するstatusの件数）を作る", "処理": ["各項目を数える"], "引数": ["cases: ケースの一覧"], "戻り値": ["統計dict"], "副作用": [], "エラー": []}
def stats(cases) -> dict:
    by_category: dict[str, int] = {}
    by_profile: dict[str, int] = {}
    by_status: dict[str, int] = {}
    by_trap: dict[str, int] = {}
    for case in cases:
        by_category[case.category] = by_category.get(case.category, 0) + 1
        by_profile[case.profile] = by_profile.get(case.profile, 0) + 1
        expect = case.data["expect"]
        status = expect.get("status") or (
            "accepted" if expect.get("accepted") else "rejected"
        )
        by_status[status] = by_status.get(status, 0) + 1
        trap = expect.get("trap")
        if trap is not None:
            by_trap[trap["kind"]] = by_trap.get(trap["kind"], 0) + 1
    return {
        "total": len(cases),
        "by_category": dict(sorted(by_category.items())),
        "by_profile": dict(sorted(by_profile.items())),
        "by_expected": dict(sorted(by_status.items())),
        "by_trap": dict(sorted(by_trap.items())),
    }


# {"責務": "Core v1 textから実行ケースの期待値（観測の全項目）を作る", "処理": ["CoreVMで実行する", "status・registers・memory_sha256・trapを期待に入れる"], "引数": ["text: Core v1 text", "memory_bytes: メモリ量", "max_steps: 上限"], "戻り値": ["(environment, expect)の組"], "副作用": [], "エラー": ["構文・検査の違反は例外"]}
def _execution_expectation(text: str, memory_bytes: int, max_steps: int):
    program = CoreParser().parse(text)
    observation = CoreVM(program, memory_bytes=memory_bytes, max_steps=max_steps).run()
    environment = {"max_steps": max_steps, "memory_bytes": memory_bytes}
    expect = {
        "status": observation["status"],
        "registers": observation["registers"],
        "memory_sha256": observation["memory_sha256"],
    }
    if "trap" in observation:
        expect["trap"] = observation["trap"]
    return environment, expect


# {"責務": "Core v1 textから parse 分類の期待値（受理と正規形、または診断）を作る", "処理": ["解析する", "受理なら正規形を、拒否なら診断のcodeと行を入れる"], "引数": ["text: Core v1 text"], "戻り値": ["expectのdict"], "副作用": [], "エラー": []}
def _parse_expectation(text: str) -> dict:
    try:
        program = CoreParser().parse(text)
    except CoreSyntaxError as exc:
        return {
            "accepted": False,
            "diagnostics": [{"code": d.code, "line": d.line} for d in exc.diagnostics],
        }
    return {"accepted": True, "canonical": CoreEmitter().emit(program)}


# {"責務": "Core v1 textから新しいケースのdictを作る（期待値は現在の実装の観測で埋める）", "処理": ["分類に応じて期待値を作る", "schema_version・id・sourceなどを入れる"], "引数": ["case_id: id", "text: Core v1 text", "category: parse または execution", "description: 説明", "memory_bytes: メモリ量", "max_steps: 上限"], "戻り値": ["ケースのdict"], "副作用": [], "エラー": ["idが空ならValueError"]}
def new_case(
    case_id: str,
    text: str,
    *,
    category: str = "execution",
    description: str = "",
    memory_bytes: int = 4096,
    max_steps: int = 10000,
) -> dict:
    if not case_id:
        raise ValueError("case id must not be empty")
    if category == "parse":
        expect = _parse_expectation(text)
        environment = {}
    elif category == "execution":
        environment, expect = _execution_expectation(text, memory_bytes, max_steps)
    else:
        raise ValueError("category must be parse or execution")
    data = {
        "schema_version": CASE_SCHEMA_VERSION,
        "id": case_id,
        "category": category,
        "profile": {"name": "core"},
        "description": description,
        "source": {"text": text},
        "expect": expect,
    }
    if environment:
        data["environment"] = environment
    return data


# {"責務": "ケースのdictをJSONファイルとして書く（検査してから書く）", "処理": ["ConformanceCase._checkで検査する", "整った形で書く"], "引数": ["path: 書く先", "data: ケースのdict"], "戻り値": [], "副作用": ["ファイルを書く"], "エラー": ["構造が不正ならValueError"]}
def write_case(path: Path, data: dict) -> None:
    ConformanceCase._check(path, data)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


# {"責務": "1ケースを実行し、期待と観測の差分を文字列にする", "処理": ["ケースを実行する", "期待と観測をJSONにして差分を出す"], "引数": ["case: ケース"], "戻り値": ["(合否, 差分テキスト)"], "副作用": [], "エラー": []}
def diff_case(case: ConformanceCase) -> tuple[bool, str]:
    import difflib

    result = ConformanceRunner().run_case(case)
    expected = json.dumps(
        result["expected"], ensure_ascii=False, indent=2, sort_keys=True
    ).splitlines(keepends=True)
    actual = json.dumps(
        result["actual"], ensure_ascii=False, indent=2, sort_keys=True
    ).splitlines(keepends=True)
    text = "".join(
        difflib.unified_diff(expected, actual, fromfile="expected", tofile="actual")
    )
    return result["status"] == "passed", text


# {"責務": "ケース集を実行し、絞り込みと失敗だけの表示をする", "処理": ["idに部分一致するものだけ選ぶ", "指定の実装で実行して結果を作る", "only_failedなら失敗だけに絞る"], "引数": ["cases: ケースの一覧", "substring: idの部分一致（省略可）", "only_failed: 失敗だけ返すか", "impl: 外部実装のコマンド（省略時はPython参照）"], "戻り値": ["報告dict（total, passed, failed, results）"], "副作用": ["外部コマンドを起動する（指定時）"], "エラー": ["選んだ結果が0件ならValueError"]}
def run_selected(
    cases,
    *,
    substring: str | None = None,
    only_failed: bool = False,
    impl: str | None = None,
) -> dict:
    selected = [c for c in cases if substring is None or substring in c.id]
    report = ConformanceRunner(impl=impl).run_cases(selected)
    if only_failed:
        report["results"] = [r for r in report["results"] if r["status"] != "passed"]
    return report


# {"責務": "ケース集をMarkdownの表にする（文書へ貼る用）", "処理": ["一覧の各行を表にする"], "引数": ["cases: ケースの一覧"], "戻り値": ["Markdownのテキスト"], "副作用": [], "エラー": []}
def export_markdown(cases) -> str:
    lines = ["| id | 分類 | profile | ファイル |", "| --- | --- | --- | --- |"]
    for row in list_cases(cases):
        lines.append(
            f"| `{row['id']}` | {row['category']} | {row['profile']} | `{row['file']}` |"
        )
    return "\n".join(lines) + "\n"


# {"責務": "同じsourceを持つケースの組を探す（空白の違いは無視する）", "処理": ["sourceを空白で正規化する", "同じものを組にする", "2件以上の組だけ返す"], "引数": ["cases: ケースの一覧"], "戻り値": ["idの一覧の一覧"], "副作用": [], "エラー": []}
def duplicate_sources(cases) -> list[list[str]]:
    groups: dict[str, list[str]] = {}
    for case in cases:
        key = " ".join(case.data["source"]["text"].split())
        groups.setdefault(key, []).append(case.id)
    return [sorted(ids) for ids in groups.values() if len(ids) > 1]


# {"責務": "実行ケースのsourceで使われている基底命令と、使われていない命令を返す", "処理": ["各行の命令名を集める", "基底29命令と比べる"], "引数": ["cases: ケースの一覧"], "戻り値": ["{used, unused}"], "副作用": [], "エラー": []}
def basis_coverage(cases) -> dict:
    basis = sorted(InstructionSet().core_v1_definitions())
    used: set[str] = set()
    for case in cases:
        if case.category != "execution":
            continue
        for line in case.data["source"]["text"].splitlines():
            head = line.split(":", 1)[-1].strip().split(None, 1)
            if head and head[0] in basis:
                used.add(head[0])
    return {"used": sorted(used), "unused": [n for n in basis if n not in used]}


# {"責務": "ケース集の検査結果（読めないもの・idの重複）を返す", "処理": ["各ケースを読む", "idの重複を探す", "1件も無ければ問題にする"], "引数": ["cases_dir: ケースのディレクトリ"], "戻り値": ["問題の文字列の一覧"], "副作用": ["ファイルを読む"], "エラー": []}
def validate(cases_dir: Path = DEFAULT_CASES) -> list[str]:
    problems: list[str] = []
    seen: dict[str, str] = {}
    paths = sorted(cases_dir.glob("*.json"))
    if not paths:
        problems.append(f"{cases_dir}: no conformance cases")
    for path in paths:
        try:
            case = ConformanceCase.load(path)
        except ValueError as exc:
            problems.append(str(exc))
            continue
        if case.id in seen:
            problems.append(f"{path.name}: id {case.id!r} is also in {seen[case.id]}")
        seen[case.id] = path.name
    return problems


_UNSAFE = re.compile(r"[^a-z0-9.\-]+")


# {"責務": "idからファイル名を作る（英小文字・数字・.-のみ）", "処理": ["許されない文字を-に置く", "前後の-を落とす"], "引数": ["case_id: id"], "戻り値": ["ファイル名（.json付き）"], "副作用": [], "エラー": ["空になればValueError"]}
def file_name_for(case_id: str) -> str:
    stem = _UNSAFE.sub("-", case_id.lower()).strip("-")
    if not stem:
        raise ValueError("case id has no usable characters for a file name")
    return f"{stem}.json"
