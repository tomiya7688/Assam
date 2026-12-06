"""リポジトリの規則検査（コミットの署名行・ブランチ名・秘密情報らしき文字列・PRO番号・古い参照）。

使い方: python tools/repo_checks.py commits BASE [HEAD]   コミットの署名行を検査
        python tools/repo_checks.py branch NAME            ブランチ名を検査
        python tools/repo_checks.py secrets                 追跡ファイルの秘密情報らしき文字列を検査
        python tools/repo_checks.py decisions               決定ログのPRO番号の連番・重複を検査
        python tools/repo_checks.py stale                   文書中の、存在しないファイルへの参照を検査
問題があれば終了コード1。
"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

ALLOWED_BRANCH = re.compile(r"^(feat|fix|docs|chore|claude)/[A-Za-z0-9._/-]+$")
TRAILER = re.compile(r"^Co-Authored-By: (?P<who>.+)$")
SECRET_PATTERNS = [
    ("AWS access key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("GitHub token", re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}")),
    (
        "private key block",
        re.compile(r"-----BEGIN (RSA |EC |OPENSSH |)PRIVATE KEY-----"),
    ),
    ("Slack token", re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}")),
]
DECISION_ROW = re.compile(r"^\| (PRO-(\d+)) \|", re.MULTILINE)
# 規則の導入より前の履歴にあり、書き換えると強制pushが必要になるため残すコミット（短いハッシュ）。
KNOWN_HISTORY_EXCEPTIONS = {"d1ea225"}
PLANNED_WORDS = (
    "予定",
    "提案",
    "未作成",
    "planned",
    "proposal",
    "not yet",
    "to be created",
    "will be",
)
DOC_REF = re.compile(
    r"`((?:doc|assam|tools|tests|examples|\.github)/[A-Za-z0-9_./\-]+\.[A-Za-z0-9]+)`"
)


# {"責務": "1つのコミットメッセージの署名行を検査する", "処理": ["Co-Authored-By行を探す", "値が none・空・メールアドレスだけのものを問題にする"], "引数": ["message: コミットメッセージ"], "戻り値": ["問題の説明の一覧"], "副作用": [], "エラー": []}
def trailer_problems(message: str) -> list[str]:
    problems = []
    for line in message.splitlines():
        match = TRAILER.match(line.strip())
        if not match:
            continue
        who = match.group("who").strip()
        if who.lower() in {"none", "null", "-", ""}:
            problems.append(f"invalid trailer: {line.strip()!r}")
        elif "<" not in who and "@" not in who and not re.search(r"\w+ \w+", who):
            problems.append(f"trailer names no author: {line.strip()!r}")
    return problems


# {"責務": "ブランチ名が規則（feat/fix/docs/chore/claude）に合うかを検査する", "処理": ["正規表現で照合する"], "引数": ["name: ブランチ名"], "戻り値": ["合えばTrue"], "副作用": [], "エラー": []}
def branch_ok(name: str) -> bool:
    return bool(ALLOWED_BRANCH.match(name))


# {"責務": "テキストから秘密情報らしき文字列を探す", "処理": ["登録済みのパターンを順に当てる", "種類と行番号を返す"], "引数": ["text: 検査するテキスト"], "戻り値": ["(種類, 行番号)の一覧"], "副作用": [], "エラー": []}
def secret_hits(text: str) -> list[tuple[str, int]]:
    hits = []
    for number, line in enumerate(text.splitlines(), 1):
        for kind, pattern in SECRET_PATTERNS:
            if pattern.search(line):
                hits.append((kind, number))
    return hits


# {"責務": "決定ログのPRO番号が1からの連番で、重複がないかを検査する", "処理": ["表の行のPRO番号を集める", "重複と欠番を探す"], "引数": ["text: 決定ログの本文"], "戻り値": ["問題の説明の一覧"], "副作用": [], "エラー": []}
def decision_problems(text: str) -> list[str]:
    numbers = [int(match.group(2)) for match in DECISION_ROW.finditer(text)]
    problems = []
    if len(numbers) != len(set(numbers)):
        duplicates = sorted({n for n in numbers if numbers.count(n) > 1})
        problems.append(f"duplicate PRO numbers: {duplicates}")
    if numbers and sorted(numbers) != list(range(1, max(numbers) + 1)):
        missing = sorted(set(range(1, max(numbers) + 1)) - set(numbers))
        problems.append(f"PRO numbers are not contiguous; missing: {missing}")
    return problems


# {"責務": "文書中のバッククォートされたファイル参照で、存在しないものを探す", "処理": ["パス状の参照を集める", "リポジトリ内に無いものを返す"], "引数": ["text: 文書の本文", "root: リポジトリのルート"], "戻り値": ["存在しない参照の一覧"], "副作用": ["ファイルの存在を調べる"], "エラー": []}
def stale_references(text: str, root: Path = ROOT) -> list[str]:
    missing = []
    for line in text.splitlines():
        if any(word in line for word in PLANNED_WORDS):
            continue  # 予定・提案として書かれた未作成のファイルは古い参照ではない
        for match in DOC_REF.finditer(line):
            target = match.group(1)
            if not (root / target).exists():
                missing.append(target)
    return sorted(set(missing))


# {"責務": "コマンドの標準出力を文字列で返す（失敗は例外）", "処理": ["gitを実行する"], "引数": ["args: 引数の列"], "戻り値": ["標準出力"], "副作用": ["gitを実行する"], "エラー": ["終了コードが0以外なら例外"]}
def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout


# {"責務": "コマンドを実行し、結果を表示して終了コードを返す", "処理": ["副コマンドごとに検査する", "問題があれば1を返す"], "引数": ["argv: 引数の列"], "戻り値": ["終了コード"], "副作用": ["標準出力へ報告する"], "エラー": ["引数が不正なら2"]}
def main(argv) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    command, rest = argv[1], argv[2:]
    problems: list[str] = []
    if command == "commits":
        base = rest[0]
        head = rest[1] if len(rest) > 1 else "HEAD"
        for sha in _git("rev-list", f"{base}..{head}").split():
            if sha[:7] in KNOWN_HISTORY_EXCEPTIONS:
                continue
            message = _git("log", "-1", "--format=%B", sha)
            problems += [f"{sha[:9]}: {p}" for p in trailer_problems(message)]
    elif command == "branch":
        if not branch_ok(rest[0]):
            problems.append(f"branch name not allowed: {rest[0]}")
    elif command == "secrets":
        for path in _git("ls-files").splitlines():
            full = ROOT / path
            if not full.is_file() or full.stat().st_size > 2_000_000:
                continue
            text = full.read_bytes().decode("utf-8", errors="ignore")
            problems += [f"{path}:{line}: {kind}" for kind, line in secret_hits(text)]
    elif command == "decisions":
        for doc in ("doc/jp/設計/決定ログ.md", "doc/en/design/decision-log.md"):
            problems += [
                f"{doc}: {p}"
                for p in decision_problems((ROOT / doc).read_text(encoding="utf-8"))
            ]
    elif command == "stale":
        for doc in sorted((ROOT / "doc").rglob("*.md")):
            for target in stale_references(doc.read_text(encoding="utf-8")):
                problems.append(f"{doc.relative_to(ROOT)}: missing reference {target}")
    else:
        print(f"unknown command: {command}")
        return 2
    for problem in problems:
        print(f"FAIL {problem}")
    if not problems:
        print(f"ok {command}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
