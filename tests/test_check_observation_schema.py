"""観測スキーマ検査（tools/check_observation_schema.py）のテスト。"""

import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import check_observation_schema as schema  # noqa: E402
from assam.core_parser import CoreParser  # noqa: E402
from assam.conformance_tools import load_dir  # noqa: E402
from assam.core_vm import CoreVM  # noqa: E402

SHA = "0" * 64


def core_halted() -> dict:
    return {"status": "halted", "registers": ["0"] * 32, "memory_sha256": SHA}


def core_trapped(trap: dict) -> dict:
    observation = core_halted()
    observation["status"] = "trapped"
    observation["trap"] = trap
    return observation


def full_halted() -> dict:
    return {"status": "halted", "registers": {"r0": 0, "r1": "x"}, "memory": {"0": 1}}


# {"責務": "正常な観測がエラーなしで通ることを確かめる", "処理": ["Coreの停止・trap各kind・Fullの観測を検査する"], "引数": [], "戻り値": [], "副作用": [], "エラー": ["問題が出ればテストが失敗する"]}
def test_valid_observations_pass():
    assert schema.check_observation(core_halted(), "core") == []
    assert schema.check_observation(full_halted(), "full") == []
    assert schema.check_observation({"status": "limit"}, "full") == []
    traps = [
        {"kind": "div_by_zero", "pc": 1},
        {
            "kind": "memory_out_of_range",
            "pc": 2,
            "address": "18446744073709551615",
            "width": 8,
        },
        {"kind": "invalid_jump_target", "pc": 3, "target": "4"},
        {"kind": "unknown_helper", "pc": 4, "id": 7},
        {"kind": "explicit", "pc": 5, "code": 9},
    ]
    for trap in traps:
        assert schema.check_observation(core_trapped(trap), "core") == [], trap


# {"責務": "必須キーの欠落を問題として返すことを確かめる", "処理": ["Coreのregisters・memory_sha256・statusを1つずつ抜く", "trapped時のtrap欠落を見る"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
def test_missing_required_keys_are_reported():
    for key in ("status", "registers", "memory_sha256"):
        observation = core_halted()
        del observation[key]
        problems = schema.check_observation(observation, "core")
        assert any("missing" in p and key in p for p in problems), key
    trapped = core_halted()
    trapped["status"] = "trapped"
    assert any("needs trap" in p for p in schema.check_observation(trapped, "core"))
    assert schema.check_observation({}, "full")


# {"責務": "型違い・範囲外・未知のキーを問題として返すことを確かめる", "処理": ["Coreのregistersの型・個数、sha256の形式、statusの値を壊す", "trapの未知kindと余分な項目を見る"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
def test_wrong_types_are_reported():
    cases = [
        ("registers", [0] * 32),
        ("registers", ["0"] * 31),
        ("registers", ["18446744073709551616"] + ["0"] * 31),
        ("memory_sha256", "A" * 64),
        ("memory_sha256", "abc"),
        ("status", "done"),
    ]
    for key, value in cases:
        observation = core_halted()
        observation[key] = value
        assert schema.check_observation(observation, "core"), (key, value)
    unknown = core_halted()
    unknown["extra"] = 1
    assert any("unknown" in p for p in schema.check_observation(unknown, "core"))
    bad_kind = core_trapped({"kind": "nope", "pc": 1})
    assert any("trap.kind" in p for p in schema.check_observation(bad_kind, "core"))
    extra = core_trapped({"kind": "explicit", "pc": 1, "code": 2, "address": "0"})
    assert any("exactly" in p for p in schema.check_observation(extra, "core"))
    wrong_pc = core_trapped({"kind": "div_by_zero", "pc": "1"})
    assert any("trap.pc" in p for p in schema.check_observation(wrong_pc, "core"))
    stray_trap = core_halted()
    stray_trap["trap"] = {"kind": "explicit", "pc": 0, "code": 0}
    assert any("only when" in p for p in schema.check_observation(stray_trap, "core"))
    full_bad = copy.deepcopy(full_halted())
    full_bad["memory"] = {"-1": 1}
    assert schema.check_observation(full_bad, "full")
    full_bad = copy.deepcopy(full_halted())
    full_bad["memory"] = {"0": 256}
    assert schema.check_observation(full_bad, "full")


# {"責務": "CoreVMの実際の観測dictが検査を通ることを確かめる", "処理": ["停止するプログラムを実行して検査する", "trapするプログラムを実行して検査する"], "引数": [], "戻り値": [], "副作用": [], "エラー": []}
def test_corevm_observation_passes():
    halted = CoreVM(
        CoreParser().parse("const r1, 1\nhalt\n"), memory_bytes=64, max_steps=100
    ).run()
    assert schema.check_observation(halted, "core") == []
    checked_trap = 0
    for case in load_dir():
        data = case.data
        if data["category"] != "execution" or data["profile"]["name"] != "core":
            continue
        env = data.get("environment", {})
        if "helpers" in env or "memory_segments" in env:
            continue
        program = CoreParser().parse(data["source"]["text"])
        observation = CoreVM(
            program,
            memory_bytes=env.get("memory_bytes", 0),
            max_steps=env.get("max_steps", 0),
        ).run()
        assert schema.check_observation(observation, "core") == [], data["id"]
        checked_trap += observation["status"] == "trapped"
    assert checked_trap > 0


# {"責務": "実リポジトリの全ケースが検査を通ることを確かめる", "処理": ["既定のディレクトリでmainを呼ぶ", "終了コードと標準出力を見る"], "引数": ["capsys: 標準出力の捕捉"], "戻り値": [], "副作用": [], "エラー": []}
def test_repository_cases_pass(capsys):
    assert schema.main([]) == 0
    assert capsys.readouterr().out.strip().startswith("ok cases=")


# {"責務": "不正なケースがFAILとして報告され終了コード1になることを確かめる", "処理": ["不正なJSONと型違いを一時ディレクトリに置く", "mainの出力と終了コードを見る"], "引数": ["tmp_path: 一時ディレクトリ", "capsys: 標準出力の捕捉"], "戻り値": [], "副作用": ["一時ファイルを書く"], "エラー": []}
def test_bad_case_is_reported(tmp_path, capsys):
    good = {
        "schema_version": 1,
        "id": "good",
        "category": "execution",
        "profile": {"name": "core", "version": "1"},
        "source": {"text": "halt\n"},
        "expect": core_halted(),
    }
    bad = copy.deepcopy(good)
    bad["id"] = "bad"
    bad["expect"]["registers"] = ["0"]
    (tmp_path / "good.json").write_text(json.dumps(good), encoding="utf-8")
    (tmp_path / "bad.json").write_text(json.dumps(bad), encoding="utf-8")
    assert schema.main([str(tmp_path)]) == 1
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 1 and out[0].startswith("FAIL bad.json ")
    (tmp_path / "bad.json").unlink()
    assert schema.main([str(tmp_path)]) == 0
    assert capsys.readouterr().out.strip() == "ok cases=1"


# {"責務": "ケースが1件もないディレクトリを失敗にすることを確かめる", "処理": ["空の一時ディレクトリでmainを呼ぶ"], "引数": ["tmp_path: 一時ディレクトリ"], "戻り値": [], "副作用": [], "エラー": []}
def test_empty_directory_fails(tmp_path):
    assert schema.main([str(tmp_path)]) == 1


# {"責務": "スクリプトを直接起動した時の出力と終了コードを確かめる", "処理": ["python tools/check_observation_schema.py を実行する"], "引数": [], "戻り値": [], "副作用": ["子プロセスを起動する"], "エラー": []}
def test_script_entry_point():
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "check_observation_schema.py")],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stdout
    assert result.stdout.startswith("ok cases=")
