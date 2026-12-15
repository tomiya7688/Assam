import importlib.util
import sys
import tarfile
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[1] / "tools" / "build_release_artifacts.py"
spec = importlib.util.spec_from_file_location("build_release_artifacts", TOOL)
tool = importlib.util.module_from_spec(spec)
sys.modules["build_release_artifacts"] = tool
spec.loader.exec_module(tool)


# {"責務": "テスト用の疑似成果物ディレクトリを作る", "処理": ["wheel・sdist 風のファイルを書く", "SHA256SUMS を生成する"], "引数": {"tmp_path": "pytest の一時ディレクトリ"}, "戻り値": "ディレクトリ Path"}
@pytest.fixture
def artifacts(tmp_path):
    (tmp_path / "b-1.0.tar.gz").write_bytes(b"sdist")
    (tmp_path / "a-1.0-py3-none-any.whl").write_bytes(b"wheel")
    (tmp_path / "c-conf.tar.gz").write_bytes(b"conf")
    tool.write_sums(tmp_path)
    return tmp_path


# {"責務": "適合性 tar.gz が決定的であることを確かめる", "処理": ["2回作って SHA-256 が同一か比べる", "メンバーがソート済み・mtime/uid/gid が 0 か確かめる"], "引数": {"tmp_path": "一時ディレクトリ"}, "戻り値": "なし"}
def test_conformance_archive_is_deterministic(tmp_path):
    first = tool.build_conformance_archive(tmp_path / "one" / "c.tar.gz")
    second = tool.build_conformance_archive(tmp_path / "two" / "c.tar.gz")
    assert tool.sha256_file(first) == tool.sha256_file(second)
    with tarfile.open(first) as tar:
        members = tar.getmembers()
    names = [m.name for m in members]
    assert names == sorted(names)
    assert "assam/data/instruction_registry.json" in names
    assert any(n.startswith("examples/conformance/") for n in names)
    assert all(m.mtime == 0 and m.uid == 0 and m.gid == 0 for m in members)
    assert all(m.uname == "" and m.gname == "" for m in members)


# {"責務": "SHA256SUMS の書式と並び順を確かめる", "処理": ["行が '<64桁hex>  <name>' か確認", "名前順で SHA256SUMS 自身を含まないか確認"], "引数": {"artifacts": "疑似成果物ディレクトリ"}, "戻り値": "なし"}
def test_sums_format_and_sorting(artifacts):
    lines = (artifacts / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    names = [line.split("  ", 1)[1] for line in lines]
    assert names == sorted(names) and len(names) == 3
    assert "SHA256SUMS" not in names
    for line in lines:
        digest, _, name = line.partition("  ")
        assert len(digest) == 64 and digest == digest.lower()
        assert digest == tool.sha256_file(artifacts / name)
    assert tool.verify_sums(artifacts) == []


# {"責務": "改ざんされたファイルを検出できることを確かめる", "処理": ["ファイルを書き換えて verify_sums と --verify の結果を見る"], "引数": {"artifacts": "疑似成果物ディレクトリ"}, "戻り値": "なし"}
def test_verify_detects_tampering(artifacts):
    (artifacts / "b-1.0.tar.gz").write_bytes(b"evil")
    assert tool.verify_sums(artifacts) == ["checksum mismatch: b-1.0.tar.gz"]
    assert tool.main(["--verify", str(artifacts)]) == 1


# {"責務": "欠落ファイルと未記載ファイルを検出できることを確かめる", "処理": ["ファイルを削除・追加して verify_sums と --verify の結果を見る"], "引数": {"artifacts": "疑似成果物ディレクトリ"}, "戻り値": "なし"}
def test_verify_detects_missing_and_unlisted(artifacts):
    (artifacts / "c-conf.tar.gz").unlink()
    assert tool.verify_sums(artifacts) == ["missing file: c-conf.tar.gz"]
    assert tool.main(["--verify", str(artifacts)]) == 1
    (artifacts / "d-extra.whl").write_bytes(b"x")
    assert "not listed in SHA256SUMS: d-extra.whl" in tool.verify_sums(artifacts)


# {"責務": "SHA256SUMS 自体が無い場合の失敗と、正常時の成功を確かめる", "処理": ["空ディレクトリと正常ディレクトリで --verify の終了コードを見る"], "引数": {"artifacts": "疑似成果物ディレクトリ", "tmp_path": "一時ディレクトリ"}, "戻り値": "なし"}
def test_verify_exit_codes(artifacts, tmp_path_factory):
    assert tool.main(["--verify", str(artifacts)]) == 0
    empty = tmp_path_factory.mktemp("empty")
    assert tool.main(["--verify", str(empty)]) == 1


# {"責務": "pyproject.toml からバージョンを読めることを確かめる", "処理": ["戻り値が X.Y.Z 形式か確認する"], "引数": {}, "戻り値": "なし"}
def test_read_project_version():
    assert tool.read_project_version().count(".") >= 2
