"""JSON schemaのずれ検査（tools/check_schema_drift.py）のテスト。"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import check_schema_drift as drift  # noqa: E402

SCHEMA = {
    "properties": {"schema_version": {}, "instructions": {}, "labels": {}},
    "required": ["schema_version", "instructions"],
}


def write_schema(directory: Path, name: str) -> None:
    (directory / name).write_text(json.dumps(SCHEMA), encoding="utf-8")


def test_matching_keys_have_no_drift():
    output = {"schema_version": 2, "instructions": [], "labels": {}}
    assert drift.compare_top_level(SCHEMA, output) == []


def test_extra_and_missing_keys_are_reported():
    output = {"instructions": [], "extra": 1}
    assert drift.compare_top_level(SCHEMA, output) == ["extra", "schema_version"]


def test_non_object_output_is_reported():
    assert drift.compare_top_level(SCHEMA, [1, 2]) == [drift.NOT_OBJECT]


def test_check_pairs_passes_when_output_matches(tmp_path):
    write_schema(tmp_path, "a.schema.json")
    pairs = (("a.schema.json", ("x",)),)

    count, problems = drift.check_pairs(
        pairs,
        lambda argv: {"schema_version": 1, "instructions": []},
        schema_dir=tmp_path,
    )

    assert count == 1
    assert problems == []


def test_check_pairs_reports_drift_line(tmp_path):
    write_schema(tmp_path, "a.schema.json")
    pairs = (("a.schema.json", ("x",)),)

    count, problems = drift.check_pairs(
        pairs,
        lambda argv: {"schema_version": 1, "instructions": [], "new_key": 1},
        schema_dir=tmp_path,
    )

    assert count == 1
    assert problems == ["DRIFT a.schema.json: new_key"]


def test_check_pairs_reports_failed_command(tmp_path):
    write_schema(tmp_path, "a.schema.json")
    pairs = (("a.schema.json", ("json", "missing.assam")),)

    def broken(argv):
        raise RuntimeError("exit code 1")

    _, problems = drift.check_pairs(pairs, broken, schema_dir=tmp_path)

    assert problems == ["FAIL json missing.assam exit code 1"]


def test_real_pairs_match_the_bundled_schemas(capsys):
    assert drift.main() == 0
    assert capsys.readouterr().out == f"ok pairs={len(drift.PAIRS)}\n"
