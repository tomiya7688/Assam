"""依存関係とGitHub Actionsの参照が固定(pin)されているかを検査する。

使い方: python tools/check_pinned_deps.py [リポジトリのルート]
検査対象は次の3種類。
1. requirements*.txt の依存行: "==" (または "===") による固定が必要。
   直接参照("name @ URL")は、gitならcommit SHA(40桁の16進)か x.y.z 形式のタグ、
   それ以外のURLなら "#sha256=" 付きが必要。
2. pyproject.toml の [project] dependencies と [project.optional-dependencies] の配列。
   検査規則は1と同じ。build-system.requires は対象外。
3. .github/workflows/*.yml の "uses:" 参照: 40桁のcommit SHA か x.y.z 形式のタグが必要。
   docker:// は "@sha256:" のダイジェストが必要。./ で始まるローカル参照は対象外。
コメント行とローカルパス(./, ../, /, file:)は検査しない。
問題があれば "FAIL <ファイル>:<行> <内容>" を表示し、終了コード1。問題がなければ "ok" と件数を表示し、終了コード0。
"""

import re
import sys
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parents[1]

# 40桁の16進数(commit SHA)と、x.y.z 形式のタグ(先頭の v は任意)。
SHA_PATTERN = re.compile(r"[0-9a-f]{40}")
TAG_PATTERN = re.compile(r"v?\d+\.\d+\.\d+")
# "==X" または "===X" だけの指定(ワイルドカードを含まない)。
EXACT_PIN_PATTERN = re.compile(r"===?\s*[^,*\s]+")
# 依存行の名前部分(名前と任意の extras)。
REQUIREMENT_NAME_PATTERN = re.compile(
    r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(\[[^\]]*\])?\s*(.*)"
)
# 文字列リテラル("..." または '...')。
QUOTED_PATTERN = re.compile(r"\"([^\"]*)\"|'([^']*)'")
# TOML の表見出し(例: [project.optional-dependencies])。
TOML_HEADER_PATTERN = re.compile(r"\s*\[([^\]]+)\]\s*$")
# TOML の配列開始(dependencies = [ / 任意のキー = [)。
TOML_DEPENDENCIES_PATTERN = re.compile(r"\s*dependencies\s*=\s*\[")
TOML_OPTIONAL_PATTERN = re.compile(r"\s*[A-Za-z0-9_.\"'-]+\s*=\s*\[")
# GitHub Actions の uses: 行(コメント部分は除く)。
USES_PATTERN = re.compile(r"\s*(?:-\s+)?uses:\s*(.+?)\s*(?:#.*)?$")


# {"責務": "文字列の中の # 以降(TOMLのコメント)を取り除く", "処理": ["引用符の外側にある # を探す", "見つかった位置より前を返す"], "引数": ["line: 1行の文字列"], "戻り値": ["コメントを除いた文字列"], "副作用": [], "エラー": [], "補足": "\"..\" と '..' の中の # は残す"}
def _strip_toml_comment(line):
    quote = None
    for index, char in enumerate(line):
        if quote:
            if char == quote:
                quote = None
        elif char in "\"'":
            quote = char
        elif char == "#":
            return line[:index]
    return line


# {"責務": "requirements の1行からコメント・オプション・環境マーカーを取り除く", "処理": ["行末の \\ を取り除く", "行内の # 以降を取り除く", "--hash などのオプションを取り除く", "; 以降の環境マーカーを取り除く"], "引数": ["line: 依存行"], "戻り値": ["依存指定の文字列(空なら対象外)"], "副作用": [], "エラー": [], "補足": "-e/--editable は依存指定として扱う"}
def _clean_requirement_line(line):
    text = line.strip()
    if not text or text.startswith("#"):
        return ""
    text = re.sub(r"\s+#.*$", "", text)
    text = re.sub(r"\s*\\$", "", text).strip()
    text = re.split(r"\s+--?[A-Za-z]", text)[0].strip()
    if text.startswith("-e ") or text.startswith("--editable "):
        text = text.split(None, 1)[1].strip()
    elif text.startswith("-"):
        # -r / -c / --index-url などの指定は依存ではないため対象外。
        return ""
    if ";" in text:
        text = text.split(";", 1)[0].strip()
    return text


# {"責務": "依存指定が局所パス(固定の対象外)かを判定する", "処理": ["./ ../ / で始まるか、file: で始まるかを見る"], "引数": ["url: @ の右側の文字列"], "戻り値": ["局所パスなら True"], "副作用": [], "エラー": [], "補足": "スキームを持つURLは局所パスではない"}
def _is_local(url):
    return url.startswith(("./", "../", "/", "file:"))


# {"責務": "git の参照(タグ・commit)が固定されているかを判定する", "処理": ["# 以降のフラグメントを取り除く", "最後の / より後の最後の @ を探す", "参照が 40桁SHA または x.y.z タグか確認する"], "引数": ["url: git の直接参照のURL"], "戻り値": ["固定されていれば None、そうでなければ問題の文字列"], "副作用": [], "エラー": [], "補足": "ssh の git@host は参照として扱わない"}
def _check_git_ref(url):
    base = url.split("#", 1)[0]
    rest = base.split("://", 1)[-1]
    path_part = rest.rsplit("/", 1)[-1] if "/" in rest else rest
    if "@" not in path_part:
        return "git の参照が commit/タグで固定されていません"
    ref = path_part.rsplit("@", 1)[1]
    if SHA_PATTERN.fullmatch(ref) or TAG_PATTERN.fullmatch(ref):
        return None
    return f"git の参照 '{ref}' が commit SHA または x.y.z 形式のタグではありません"


# {"責務": "pip の依存指定 1件が固定されているかを判定する", "処理": ["直接参照(@)なら参照の種類に応じて判定する", "名前の後の指定が ==X だけか確認する"], "引数": ["spec: 依存指定の文字列"], "戻り値": ["問題がなければ None、問題があれば説明の文字列"], "副作用": [], "エラー": [], "補足": "局所パスの直接参照は None を返す"}
def _check_requirement(spec):
    if "@" in spec and not spec.lstrip().startswith("@"):
        name, _, url = spec.partition("@")
        url = url.strip()
        if _is_local(url):
            return None
        if "://" not in url:
            return f"未対応の直接参照 '{url}' です"
        if url.startswith("git+") or url.startswith("git@"):
            return _check_git_ref(url.split("git+", 1)[-1])
        if "sha256=" in url.split("#", 1)[-1]:
            return None
        return "直接参照のURLに commit/タグまたは sha256 が指定されていません"
    match = REQUIREMENT_NAME_PATTERN.fullmatch(spec)
    if not match:
        return f"依存指定 '{spec}' を解釈できません"
    version = match.group(3).strip()
    if not version:
        return (
            f"'{match.group(1)}' にバージョン指定がありません(== による固定が必要です)"
        )
    if EXACT_PIN_PATTERN.fullmatch(version):
        return None
    return f"'{match.group(1)}' が == で固定されていません(指定: {version})"


# {"責務": "GitHub Actions の uses: 参照 1件が固定されているかを判定する", "処理": ["ローカル参照(./)は対象外とする", "docker:// は @sha256: の有無を見る", "@ で分けた参照が 40桁SHA または x.y.z タグか確認する"], "引数": ["value: uses: の値"], "戻り値": ["問題がなければ None、問題があれば説明の文字列"], "副作用": [], "エラー": [], "補足": "main などのブランチ名は問題として返す"}
def _check_uses(value):
    if value.startswith("./"):
        return None
    if value.startswith("docker://"):
        if re.search(r"@sha256:[0-9a-f]{64}$", value):
            return None
        return f"docker 参照 '{value}' に @sha256: のダイジェストがありません"
    if "@" not in value:
        return f"uses '{value}' に参照(@ref)がありません"
    ref = value.rsplit("@", 1)[1]
    if SHA_PATTERN.fullmatch(ref) or TAG_PATTERN.fullmatch(ref):
        return None
    return f"uses '{value}' の参照 '{ref}' は40桁のcommit SHA または x.y.z 形式のタグではありません"


# {"責務": "パスからファイルの種類(pip/pyproject/workflow)を判定する", "処理": ["ファイル名で requirements*.txt と pyproject.toml を見る", "拡張子が .yml/.yaml なら workflow とする"], "引数": ["path_name: ファイルのパス"], "戻り値": ["種類の文字列、対象外なら None"], "副作用": [], "エラー": [], "補足": "パスの置き場所は見ない"}
def _file_kind(path_name):
    path = Path(path_name)
    if re.fullmatch(r"requirements.*\.txt", path.name):
        return "requirement"
    if path.name == "pyproject.toml":
        return "pyproject"
    if path.suffix in {".yml", ".yaml"}:
        return "uses"
    return None


# {"責務": "requirements の依存行を取り出す", "処理": ["各行を _clean_requirement_line で整える", "空でない指定を (行番号, 指定) として集める"], "引数": ["text: ファイルの中身"], "戻り値": ["(行番号, 指定) の list"], "副作用": [], "エラー": [], "補足": "行番号は1から数える"}
def _requirement_items(text):
    items = []
    for number, line in enumerate(text.splitlines(), start=1):
        spec = _clean_requirement_line(line)
        # 局所パス(-e ./x など)は固定の対象外。
        if spec and not _is_local(spec):
            items.append((number, spec))
    return items


# {"責務": "pyproject.toml の依存配列の文字列を取り出す", "処理": ["[project] の dependencies と [project.optional-dependencies] の配列を追う", "配列の中の文字列リテラルを (行番号, 指定) として集める", "配列の ] が現れたら終了する"], "引数": ["text: ファイルの中身"], "戻り値": ["(行番号, 指定) の list"], "副作用": [], "エラー": [], "補足": "build-system.requires は対象外"}
def _pyproject_items(text):
    items = []
    section = ""
    in_array = False
    for number, raw in enumerate(text.splitlines(), start=1):
        line = _strip_toml_comment(raw)
        if not in_array:
            header = TOML_HEADER_PATTERN.fullmatch(line)
            if header:
                section = header.group(1).strip()
                continue
            if section == "project" and TOML_DEPENDENCIES_PATTERN.match(line):
                line = line[line.index("[") + 1 :]
            elif (
                section == "project.optional-dependencies"
                and TOML_OPTIONAL_PATTERN.match(line)
            ):
                line = line[line.index("[") + 1 :]
            else:
                continue
            in_array = True
        for quoted in QUOTED_PATTERN.finditer(line):
            value = quoted.group(1) if quoted.group(1) is not None else quoted.group(2)
            items.append((number, value))
        # 文字列を除いた残りに ] があれば配列の終わり。
        if "]" in QUOTED_PATTERN.sub("", line):
            in_array = False
    return items


# {"責務": "GitHub Actions の uses: 参照を取り出す", "処理": ["各行を USES_PATTERN で照合する", "値の引用符を外す", "値を (行番号, 値) として集める"], "引数": ["text: ワークフローの中身"], "戻り値": ["(行番号, 値) の list"], "副作用": [], "エラー": [], "補足": "コメント行は照合されない"}
def _uses_items(text):
    items = []
    for number, line in enumerate(text.splitlines(), start=1):
        match = USES_PATTERN.fullmatch(line)
        if match:
            value = match.group(1).strip().strip("'\"")
            items.append((number, value))
    return items


# {"責務": "ファイル1件から検査対象の項目を集める", "処理": ["ファイルの種類を判定する", "種類に応じた抽出関数を呼ぶ", "(種類, 行番号, 指定) の list を返す"], "引数": ["path_name: ファイルのパス(表示にも使う)", "text: ファイルの中身"], "戻り値": ["(種類, 行番号, 指定) の list。対象外のファイルなら空"], "副作用": [], "エラー": [], "補足": "件数の集計にも使う"}
def collect_items(path_name, text):
    kind = _file_kind(path_name)
    if kind == "requirement":
        return [
            ("requirement", number, spec) for number, spec in _requirement_items(text)
        ]
    if kind == "pyproject":
        return [("pyproject", number, spec) for number, spec in _pyproject_items(text)]
    if kind == "uses":
        return [("uses", number, value) for number, value in _uses_items(text)]
    return []


# {"責務": "1ファイルの固定状態を検査して問題の一覧を返す(テスト用の純粋関数)", "処理": ["collect_items で項目を集める", "項目ごとに固定の判定を行う", "問題を '<パス>:<行> <内容>' の文字列にする"], "引数": ["path_name: ファイルのパス", "text: ファイルの中身"], "戻り値": ["問題の文字列の list(問題がなければ空)"], "副作用": [], "エラー": [], "補足": "ファイルは読まない"}
def check_text(path_name, text):
    problems = []
    for kind, number, spec in collect_items(path_name, text):
        if kind == "uses":
            message = _check_uses(spec)
        else:
            message = _check_requirement(spec)
        if message:
            problems.append(f"{path_name}:{number} {message}")
    return problems


# {"責務": "リポジトリ内の検査対象ファイルを列挙する", "処理": ["requirements*.txt を再帰的に探す(. で始まる階層と build は除外)", "pyproject.toml をルートから探す", ".github/workflows の .yml/.yaml を探す"], "引数": ["root: リポジトリのルート"], "戻り値": ["ルートからの相対パス(posix形式)の sorted list"], "副作用": [], "エラー": [], "補足": "見つからない場合は空の list"}
def _target_files(root):
    found = set()
    for path in root.rglob("requirements*.txt"):
        relative = path.relative_to(root)
        if any(part.startswith(".") or part == "build" for part in relative.parts[:-1]):
            continue
        found.add(relative.as_posix())
    if (root / "pyproject.toml").is_file():
        found.add("pyproject.toml")
    workflows = root / ".github" / "workflows"
    if workflows.is_dir():
        for path in workflows.iterdir():
            if path.suffix in {".yml", ".yaml"} and path.is_file():
                found.add(path.relative_to(root).as_posix())
    return sorted(found)


# {"責務": "リポジトリ全体を検査し、結果を表示して終了コードを返す", "処理": ["対象ファイルを列挙する", "各ファイルの問題を FAIL 行として表示する", "項目数を種類ごとに数える", "問題がなければ ok と件数を表示する"], "引数": ["argv: 引数の list(省略時は sys.argv[1:])"], "戻り値": ["問題があれば 1、なければ 0"], "副作用": ["標準出力に結果を書く"], "エラー": ["ファイルが読めない場合は例外を送出する"], "補足": "引数のルートを省略するとこのリポジトリを検査する"}
def main(argv=None):
    args = sys.argv[1:] if argv is None else list(argv)
    root = Path(args[0]).resolve() if args else DEFAULT_ROOT
    problems = []
    counts = {"requirement": 0, "pyproject": 0, "uses": 0}
    files = _target_files(root)
    for relative in files:
        text = (root / relative).read_text(encoding="utf-8")
        for kind, _number, _spec in collect_items(relative, text):
            counts[kind] += 1
        problems.extend(check_text(relative, text))
    for problem in problems:
        print(f"FAIL {problem}")
    if problems:
        return 1
    print(
        f"ok files={len(files)} requirements={counts['requirement']} "
        f"pyproject={counts['pyproject']} uses={counts['uses']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
