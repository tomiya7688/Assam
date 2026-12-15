"""Build the release artifacts (wheel, sdist, conformance bundle) and SHA256SUMS.

Usage:
    python tools/build_release_artifacts.py OUT_DIR [--version X.Y.Z]
    python tools/build_release_artifacts.py --verify DIR
"""

import argparse
import gzip
import hashlib
import io
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUMS_NAME = "SHA256SUMS"


# {"責務": "pyproject.toml の [project].version を取り出す", "処理": ["pyproject.toml を読む", "[project] セクションを切り出す", "version = \"...\" を正規表現で探す (tomllib は 3.11+ のため使わない)"], "引数": {"root": "リポジトリのルート Path"}, "戻り値": "バージョン文字列。見つからなければ ValueError"}
def read_project_version(root: Path = ROOT) -> str:
    text = (root / "pyproject.toml").read_text(encoding="utf-8")
    # [project] セクションだけを対象にする（次のセクション見出しまで）
    section = re.search(r"^\[project\]\s*$(.*?)(?=^\[|\Z)", text, re.S | re.M)
    if section is None:
        raise ValueError("pyproject.toml has no [project] section")
    match = re.search(r'^version\s*=\s*"([^"]+)"', section.group(1), re.M)
    if match is None:
        raise ValueError("pyproject.toml [project] has no version")
    return match.group(1)


# {"責務": "適合性バンドルに入れるファイルの一覧を決める", "処理": ["examples/conformance 配下の全ファイルを集める", "assam/data の instruction_registry.json と *.schema.json を追加する", "アーカイブ内パスでソートして返す"], "引数": {"root": "リポジトリのルート Path"}, "戻り値": "(アーカイブ内パス, 実ファイル Path) のソート済みリスト"}
def conformance_members(root: Path = ROOT) -> list[tuple[str, Path]]:
    members: dict[str, Path] = {}
    conformance = root / "examples" / "conformance"
    for path in conformance.rglob("*"):
        if path.is_file() and "__pycache__" not in path.parts:
            members[path.relative_to(root).as_posix()] = path
    data = root / "assam" / "data"
    for path in [data / "instruction_registry.json", *data.glob("*.schema.json")]:
        if path.is_file():
            members[path.relative_to(root).as_posix()] = path
    if not members:
        raise ValueError("no conformance files found")
    return sorted(members.items())


# {"責務": "決定的な（同じ入力なら同一バイト列の）適合性 tar.gz を作る", "処理": ["メンバーを名前順に並べる", "mtime=0・uid/gid=0・uname/gname 空・権限固定の TarInfo を作る", "メモリ上で tar を作り、gzip ヘッダの mtime=0 で圧縮して書き出す"], "引数": {"dest": "出力する .tar.gz の Path", "root": "リポジトリのルート Path"}, "戻り値": "dest"}
def build_conformance_archive(dest: Path, root: Path = ROOT) -> Path:
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for name, path in conformance_members(root):
            data = path.read_bytes()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mtime = 0
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            info.mode = 0o644
            tar.addfile(info, io.BytesIO(data))
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("wb") as handle:
        # filename を空・mtime=0 にして gzip ヘッダを固定する
        with gzip.GzipFile(
            filename="", mode="wb", fileobj=handle, mtime=0, compresslevel=9
        ) as gz:
            gz.write(raw.getvalue())
    return dest


# {"責務": "ファイルの SHA-256 を16進文字列で返す", "処理": ["1MiB ずつ読んで hashlib.sha256 に流す"], "引数": {"path": "対象ファイル Path"}, "戻り値": "小文字16進ダイジェスト"}
def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


# {"責務": "SHA256SUMS の対象ファイルを選ぶ", "処理": ["wheel・sdist・適合性 tar.gz を拾う", "SHA256SUMS 自身は除く", "名前順に並べる"], "引数": {"directory": "成果物のディレクトリ"}, "戻り値": "ファイル Path のソート済みリスト"}
def artifact_files(directory: Path) -> list[Path]:
    files = [
        p
        for p in directory.iterdir()
        if p.is_file() and p.name != SUMS_NAME and p.name.endswith((".whl", ".tar.gz"))
    ]
    return sorted(files, key=lambda p: p.name)


# {"責務": "SHA256SUMS を書き出す", "処理": ["対象ファイルごとに '<hex>  <name>' の行を作る", "名前順・LF 改行・末尾改行ありで書く"], "引数": {"directory": "成果物のディレクトリ"}, "戻り値": "書き出した SHA256SUMS の Path"}
def write_sums(directory: Path) -> Path:
    files = artifact_files(directory)
    if not files:
        raise ValueError(f"no artifacts in {directory}")
    lines = [f"{sha256_file(p)}  {p.name}\n" for p in files]
    target = directory / SUMS_NAME
    target.write_bytes("".join(lines).encode("utf-8"))
    return target


# {"責務": "SHA256SUMS を再計算して照合する", "処理": ["SHA256SUMS を読み行ごとに解析する", "各ファイルの存在と SHA-256 を比較する", "SHA256SUMS に載らない成果物も不一致として報告する"], "引数": {"directory": "成果物のディレクトリ"}, "戻り値": "問題点メッセージのリスト（空なら一致）"}
def verify_sums(directory: Path) -> list[str]:
    sums = directory / SUMS_NAME
    if not sums.is_file():
        return [f"missing {SUMS_NAME}"]
    problems: list[str] = []
    listed: set[str] = set()
    for number, line in enumerate(
        sums.read_text(encoding="utf-8").splitlines(), start=1
    ):
        match = re.fullmatch(r"([0-9a-f]{64})  ([^/\\]+)", line)
        if match is None:
            problems.append(f"{SUMS_NAME}:{number}: malformed line")
            continue
        expected, name = match.groups()
        listed.add(name)
        path = directory / name
        if not path.is_file():
            problems.append(f"missing file: {name}")
        elif sha256_file(path) != expected:
            problems.append(f"checksum mismatch: {name}")
    for path in artifact_files(directory):
        if path.name not in listed:
            problems.append(f"not listed in {SUMS_NAME}: {path.name}")
    if not listed:
        problems.append(f"{SUMS_NAME} lists no files")
    return problems


# {"責務": "クリーンコピーから wheel と sdist をビルドする", "処理": ["古い build/ や egg-info を持ち込まないよう一時ディレクトリへコピーする", "python -m build --outdir を実行する"], "引数": {"out_dir": "成果物の出力先", "root": "リポジトリのルート Path"}, "戻り値": "なし（失敗時は CalledProcessError）"}
def build_dist(out_dir: Path, root: Path = ROOT) -> None:
    with tempfile.TemporaryDirectory(prefix="assam-release-") as tmp:
        source = Path(tmp) / "source"
        shutil.copytree(
            root,
            source,
            ignore=shutil.ignore_patterns(
                ".git",
                ".claude",
                "build",
                "dist",
                "*.egg-info",
                "__pycache__",
                ".pytest_cache",
                ".ruff_cache",
                "node_modules",
            ),
        )
        command = [sys.executable, "-m", "build", "--outdir", str(out_dir), str(source)]
        print("+", " ".join(command), flush=True)
        subprocess.run(command, check=True)


# {"責務": "コマンドラインの入口", "処理": ["--verify なら照合して終了コードを返す", "そうでなければ出力先を空にして wheel・sdist・適合性 tar.gz・SHA256SUMS を作る", "作成後に自己照合する"], "引数": {"argv": "コマンドライン引数（省略時は sys.argv[1:]）"}, "戻り値": "終了コード（0=成功、1=失敗）"}
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out_dir", nargs="?", help="output directory")
    parser.add_argument("--version", help="release version (default: pyproject.toml)")
    parser.add_argument("--verify", metavar="DIR", help="verify SHA256SUMS in DIR")
    args = parser.parse_args(argv)

    if args.verify:
        problems = verify_sums(Path(args.verify))
        for problem in problems:
            print(f"FAIL: {problem}", file=sys.stderr)
        if not problems:
            print(f"OK: {args.verify}")
        return 1 if problems else 0
    if not args.out_dir:
        parser.error("OUT_DIR is required")

    version = args.version or read_project_version()
    out_dir = Path(args.out_dir).resolve()
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    build_dist(out_dir)
    build_conformance_archive(out_dir / f"assam-conformance-{version}.tar.gz")
    write_sums(out_dir)
    problems = verify_sums(out_dir)
    for problem in problems:
        print(f"FAIL: {problem}", file=sys.stderr)
    for path in sorted(out_dir.iterdir()):
        print(path.name)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
