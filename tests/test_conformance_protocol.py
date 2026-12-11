"""conformance runnerの契約(偽の成功を出さない・参照実装のプロトコル・ケース形式schema)の検査。"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest import mock

import jsonschema
import pytest

from assam import conformance_tools as tools
from assam.cli import main
from assam.conformance_case import ConformanceCase
from assam.conformance_runner import ConformanceRunner

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "examples" / "conformance" / "cases"
SCHEMA = ROOT / "assam" / "data" / "conformance-case-v1.schema.json"
PARSE_CASE = CASES / "parse-golden-canonical.json"


# {"責務": "実行ファイルと引数を、このOSの引用規則で1つのコマンド文字列にする", "処理": ["Windowsはlist2cmdline、それ以外はshlex.join"], "引数": ["args: 実行ファイルと引数"], "戻り値": ["コマンド文字列"], "副作用": [], "エラー": []}
def command_line(*args: str) -> str:
    if os.name == "nt":
        return subprocess.list2cmdline(args)
    import shlex

    return shlex.join(args)


@pytest.mark.parametrize("name", ["missing", "empty"])
def test_run_without_any_case_fails(tmp_path, name, capsys):
    (tmp_path / "empty").mkdir()
    directory = str(tmp_path / name)
    assert main(["conformance", "run", "--cases", directory]) != 0
    assert main(["conformance", "validate", "--cases", directory]) != 0


def test_filter_matching_nothing_fails():
    assert main(["conformance", "run", "--filter", "no-such-case-id"]) != 0


@pytest.mark.parametrize("extra", [["--filter", "parse"], ["--only-failed"]])
def test_selection_options_still_run_the_external_implementation(extra):
    broken = command_line(sys.executable, "-c", "import sys; sys.exit(3)")
    assert main(["conformance", "run", "--impl", broken, *extra]) == 1


def test_external_command_path_may_contain_spaces(tmp_path):
    script = tmp_path / "dir with space" / "impl.py"
    script.parent.mkdir()
    script.write_text(
        "import json\nprint(json.dumps({'accepted': True, 'canonical': 'x'}))\n",
        encoding="utf-8",
    )
    runner = ConformanceRunner(impl=command_line(sys.executable, str(script)))
    result = runner.run_case(ConformanceCase.load(PARSE_CASE))
    assert result["status"] == "failed", result


def test_comparison_distinguishes_json_types(tmp_path):
    expect = ConformanceCase.load(PARSE_CASE).data["expect"]
    script = tmp_path / "impl.py"
    script.write_text(
        "import json\nprint(json.dumps(%r))\n" % dict(expect, accepted=1),
        encoding="utf-8",
    )
    runner = ConformanceRunner(impl=command_line(sys.executable, str(script)))
    assert runner.run_case(ConformanceCase.load(PARSE_CASE))["status"] == "failed"


def test_reference_implementation_speaks_the_protocol():
    with mock.patch.dict(os.environ, {"PYTHONPATH": str(ROOT)}):
        impl = command_line(sys.executable, "-m", "assam.cli")
        report = ConformanceRunner(impl=impl).run_directory(CASES)
    assert report["total"] > 0
    assert report["failed"] == 0, [
        r for r in report["results"] if r["status"] != "passed"
    ][:3]


def test_conformance_case_command_rejects_a_broken_case(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text("{}", encoding="utf-8")
    assert main(["conformance-case", str(path)]) != 0


@pytest.mark.parametrize(
    "text, steps, status",
    [("Move r1 1\nDivide r1 r1 0\nHalt", 10, "trapped"), ("x:\nJump x", 3, "limit")],
)
def test_full_observation_uses_the_documented_statuses(tmp_path, text, steps, status):
    data = {
        "schema_version": 1,
        "id": "tmp.full",
        "category": "execution",
        "profile": {"name": "full"},
        "source": {"text": text},
        "environment": {"max_steps": steps},
        "expect": {"status": status},
    }
    path = tmp_path / "c.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    result = ConformanceRunner().run_case(ConformanceCase.load(path))
    assert result["status"] == "passed", result


def schema_validator():
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    return jsonschema.Draft202012Validator(schema)


def test_every_shipped_case_matches_the_schema():
    validator = schema_validator()
    for case in tools.load_dir(CASES):
        assert list(validator.iter_errors(case.data)) == [], case.path.name


# {"責務": "出荷ケースを1か所だけ壊した版を作る", "処理": ["コピーしてキー経路の値を置くか削除する"], "引数": ["base: 元のケースdict", "keys: キーの経路", "value: 置く値(Ellipsisなら削除)"], "戻り値": ["壊したdict"], "副作用": [], "エラー": []}
def mutate(base: dict, keys: tuple, value):
    data = copy.deepcopy(base)
    node = data
    for key in keys[:-1]:
        node = node[key]
    if value is ...:
        del node[keys[-1]]
    else:
        node[keys[-1]] = value
    return data


MUTATIONS = [
    ("parse", ("schema_version",), 2),
    ("parse", ("schema_version",), True),
    ("parse", ("id",), ""),
    ("parse", ("category",), "translation"),
    ("parse", ("profile",), {"name": "full"}),
    ("parse", ("profile", "version"), "2"),
    ("parse", ("source",), {}),
    ("parse", ("expect", "accepted"), 1),
    ("parse", ("expect", "canonical"), ...),
    ("parse", ("unknown",), 1),
    ("execution", ("environment", "maxsteps"), 1),
    ("execution", ("environment", "max_steps"), -1),
    ("execution", ("environment", "memory_bytes"), "4096"),
    ("execution", ("environment",), []),
    ("execution", ("expect", "status"), "running"),
    ("execution", ("expect", "registres"), []),
    ("execution", ("expect", "memory"), []),
    ("execution", ("expect", "trap"), "x"),
    ("execution", ("expect", "registers"), 0),
    ("execution", ("expect", "memory_sha256"), 0),
    ("parse", ("expect", "diagnostics"), "x"),
]


@pytest.mark.parametrize("kind, keys, value", MUTATIONS)
def test_schema_and_loader_reject_the_same_broken_cases(tmp_path, kind, keys, value):
    name = "parse-golden-canonical.json" if kind == "parse" else "core1-ld64-0.json"
    base = json.loads((CASES / name).read_text(encoding="utf-8"))
    data = mutate(base, keys, value)
    assert list(schema_validator().iter_errors(data)), "schema accepted it"
    path = tmp_path / "c.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError):
        ConformanceCase.load(path)


# JSON Schemaは1.0を整数1と区別できない。loaderだけがschemaより厳しい既知の差を固定する
@pytest.mark.parametrize(
    "keys", [("schema_version",), ("environment", "max_steps")], ids=str
)
def test_loader_rejects_integral_floats_that_the_schema_cannot(tmp_path, keys):
    base = json.loads((CASES / "core1-ld64-0.json").read_text(encoding="utf-8"))
    data = mutate(base, keys, 1.0)
    assert list(schema_validator().iter_errors(data)) == []
    path = tmp_path / "c.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError):
        ConformanceCase.load(path)


# 不正なバイトを置換文字に直すと期待値と一致しうるため、標準出力は厳密に読む
def test_external_output_must_be_valid_utf8(tmp_path):
    case = {
        "schema_version": 1,
        "id": "replacement-character",
        "category": "execution",
        "profile": {"name": "full"},
        "source": {"text": 'Move r1 "\ufffd"\nHalt\n'},
        "expect": {"status": "halted", "registers": {"r1": "\ufffd"}},
    }
    path = tmp_path / "case.json"
    path.write_text(json.dumps(case), encoding="utf-8")
    loaded = ConformanceCase.load(path)
    script = tmp_path / "impl.py"
    script.write_text(
        "import sys\n"
        'sys.stdout.buffer.write(b\'{"status": "halted", \'\n'
        '    b\'"registers": {"r1": "\\xff"}}\')\n',
        encoding="utf-8",
    )
    runner = ConformanceRunner(impl=f'"{sys.executable}" "{script}"')
    assert runner.run_case(loaded)["status"] == "error"


# Fullは文字列と整数の番地を混ぜて使えるので、上限到達でも観測できること
def test_full_observation_allows_mixed_address_types(tmp_path):
    case = {
        "schema_version": 1,
        "id": "mixed-addresses",
        "category": "execution",
        "profile": {"name": "full"},
        "source": {"text": 'Move r1 "x"\nStore r1 2\nStore 0 1\nx:\nJump x\n'},
        "environment": {"max_steps": 5},
        "expect": {"status": "limit", "memory": {"0": 1, "x": 2}},
    }
    path = tmp_path / "case.json"
    path.write_text(json.dumps(case), encoding="utf-8")
    assert (
        ConformanceRunner().run_case(ConformanceCase.load(path))["status"] == "passed"
    )
