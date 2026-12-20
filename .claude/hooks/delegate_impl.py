"""PreToolUse フック: 実装はサブエージェントに任せる方針を強制する。
  1) 主担当(agent_id なし)がソースコードを Edit / Write / NotebookEdit するのを拒否する
  2) 主担当とサブエージェントの Bash / PowerShell がソースコードに書き込むのを拒否する
     (sed -i、perl -i、tee、リダイレクト、python の書込み、Set-Content、Out-File、Add-Content、
      Copy-Item、Move-Item、cp、mv、[IO.File]::WriteAll 系)
  3) Agent / Task の呼び出しで、使うモデルが決まらないものを拒否する
  4) sonnet / opus の呼び出し回数が上限を超えたら拒否する(セッションごとにカウントを保存する)
拒否は permissionDecision "deny" の JSON を返す。通す時と例外・不正な入力は、何も出力せず終了コード0。
"""

import json
import os
import re
import sys
import tempfile

EDIT_TOOLS = ("Edit", "Write", "NotebookEdit")
AGENT_TOOLS = ("Agent", "Task")
BASH_TOOLS = ("Bash", "PowerShell")
SOURCE_EXTENSIONS = tuple(
    ".py .gd .js .jsx .ts .tsx .mjs .cjs .cs .cpp .cc .c .h .hpp .rs .go .java .kt .swift .rb .php "
    ".lua .sh .ps1 .psm1 .bat .cmd .html .css .scss .vue .svelte .sql .shader .glsl .gdshader .ipynb".split()
)
# model の指定が必須になる汎用の型(None は subagent_type の省略)
GENERIC_TYPES = (None, "", "general-purpose", "claude")
# モデル系統ごとの呼び出し上限(haiku は上限なし)
MODEL_LIMITS = {"sonnet": 18, "opus": 2}
# 端末固有の作業用フォルダは配布版では持たない
SCRATCH_DIR = None

# ソース拡張子で終わるパスを探す(拡張子の直後に英数字が続かないものだけ)
SOURCE_PATTERN = re.compile(
    r"\.(?:" + "|".join(re.escape(ext[1:]) for ext in SOURCE_EXTENSIONS) + r")(?!\w)",
    re.IGNORECASE,
)
# 空白・引用符・区切り記号で区切った語
WORD_TOKEN = re.compile(r"[^\s\"'`|;&<>()]+")
# リダイレクト(> と >>)の書込み先。比較演算の => や -> や <= は除く
REDIRECT_PATH = re.compile(r"(?<![<\-=])>{1,2}\s*[\"']?([^\s\"'|;&<>]+)")
# リダイレクト全体(2>/dev/null や >x.log など)。宛先の判定から取り除くために使う
REDIRECT_ANY = re.compile(r"\d*[<>]+&?\S*")
# sed の区間(次のパイプや区切りまで)と、その中の -i / --in-place
SED_SEGMENT = re.compile(r"\bsed\b[^|;&\n]*")
SED_INPLACE_FLAG = re.compile(r"\s(?:-[A-Za-z]*i|--in-place)")
# perl の区間と、その中の -i(-pi、-i.bak など。-Mstrict など他の引数とは区別する)
PERL_SEGMENT = re.compile(r"\bperl\b[^|;&\n]*")
PERL_INPLACE_FLAG = re.compile(r"\s-[plnaF]*i")
# tee の区間(次のパイプや区切りまで)
TEE_SEGMENT = re.compile(r"\btee\b[^|;&\n]*")
# Set-Content / Out-File / Add-Content の区間(PowerShell の書込み。大文字小文字は問わない)
SET_SEGMENT = re.compile(
    r"\b(?:Set-Content|Out-File|Add-Content)\b[^|;&\n]*", re.IGNORECASE
)
# cp / mv / Copy-Item / Move-Item の区間(宛先だけを書込みの対象とみなす)
COPY_SEGMENT = re.compile(r"\b(?:cp|mv|Copy-Item|Move-Item)\b[^|;&\n]*", re.IGNORECASE)
# -Destination の直後の語(宛先の指定)
DESTINATION_FLAG = re.compile(r"-Destination\s+[\"']?([^\s\"'|;&<>]+)", re.IGNORECASE)
# [IO.File]::WriteAll 系 / AppendAll 系の区間(PowerShell の書込み)
NET_WRITE_SEGMENT = re.compile(
    r"\[(?:System\.)?IO\.File\]::(?:WriteAll|AppendAll)\w*[^;|&\n]*", re.IGNORECASE
)
# python 呼び出しと、ファイルへ書く書き方(open のモードが w / a、write_text、write()
PYTHON_CALL = re.compile(r"\bpython3?\b")
PYTHON_WRITE = re.compile(r"open\([^)]*['\"][wa]['\"]|write_text\(|write\(")
# ヒアドキュメントの開始(<<'EOF' や <<-EOF)。字下げを許すか(-)と区切り語を取り出す
HEREDOC_START = re.compile(r"<<(-?)\s*([\"']?)([A-Za-z_][\w.-]*)\2")
# 引用符で囲まれた文字列(二重引用符は \" を含めて読む)
QUOTED = re.compile(r"\"(?:\\.|[^\"\\])*\"|'[^']*'")

EDIT_REASON = (
    "[delegate_impl] 主担当はソースコードを直接編集できません。"
    'Agent ツールで subagent_type="implementer"(haiku、基本)、難しい実装は "implementer-sonnet"、'
    '設計をまたぐ難所は "implementer-opus" に、対象ファイル・変更内容・検証コマンドを渡して書かせてください。'
    "Bash などで回り込んで書かないでください。"
    '呼び出し例: Agent(subagent_type="implementer", model="haiku", description="…", prompt="対象ファイル: … / 変更内容: … / 検証コマンド: …")'
)
BASH_REASON = (
    "[delegate_impl] Bash でソースを書かないでください。"
    "実装は implementer などの担当に、対象ファイルと変更内容を渡してください"
)
AGENT_REASON = (
    "[delegate_impl] サブエージェントのモデルが指定されていません。model を指定して呼び直してください。"
    '基本は "haiku"、高度な作業は "sonnet" か "opus" です。'
    '呼び出し例: Agent(subagent_type="general-purpose", model="haiku", …)'
)
QUOTA_REASON = (
    "[delegate_impl] {family} の呼び出しが上限に達しました(現在 {used} 回、上限 {limit} 回)。"
    "haiku で対応するか、主担当で判断してください。"
)
QUOTA_STATE_REASON = (
    "[delegate_impl] sonnet / opus の呼び出し回数を読み取れないため、この呼び出しは拒否します。"
    "回数ファイル({path})を確かめるか削除してから呼び直してください。"
)
QUOTA_SAVE_REASON = (
    "[delegate_impl] sonnet / opus の呼び出し回数を保存できないため、この呼び出しは拒否します。"
    "一時フォルダへの書込みを確かめてから呼び直してください。"
)


# {
#   "責務": {"normalize": "パスを比較できる形にそろえる"},
#   "処理": ["相対パスを基準フォルダに結合する", "区切り文字と .. を整理する", "実体パスに直し、大文字小文字をそろえる"],
#   "引数": {"path": "対象のパス", "cwd": "相対パスの基準フォルダ"},
#   "戻り値": {"normalized": "正規化した絶対パス"}
# }
def normalize(path, cwd=""):
    joined = path if os.path.isabs(path) else os.path.join(cwd, path)
    return os.path.normcase(os.path.realpath(os.path.normpath(joined)))


# {
#   "責務": {"relative_inside": "パスがフォルダの下にある場合に、そこからの相対部分を返す"},
#   "処理": ["基準フォルダを正規化する", "前方一致を区切り文字込みで判定する"],
#   "引数": {"target": "正規化済みの対象パス", "base": "基準フォルダ"},
#   "戻り値": {"relative": "フォルダの下なら相対パス、違えば None"}
# }
def relative_inside(target, base):
    prefix = normalize(base).rstrip(os.sep) + os.sep
    return target[len(prefix) :] if target.startswith(prefix) else None


# {
#   "責務": {"home_dir": "利用者のホームフォルダを返す"},
#   "処理": ["USERPROFILE を優先し、無ければ ~ を展開する"],
#   "引数": {},
#   "戻り値": {"home": "ホームフォルダのパス"}
# }
def home_dir():
    return os.environ.get("USERPROFILE") or os.path.expanduser("~")


# {
#   "責務": {"is_exempt": "主担当でも編集してよい場所かを判定する"},
#   "処理": ["プロジェクト外の一時フォルダの下なら許可する", "ホームの .claude の下なら許可する", ".claude/worktrees の下は許可しない"],
#   "引数": {"target": "正規化済みの対象パス"},
#   "戻り値": {"exempt": "許可する場所なら True"}
# }
def is_exempt(target):
    scratch = [SCRATCH_DIR, os.environ.get("TEMP"), os.environ.get("TMP")]
    # Linux は TEMP/TMP が無いことが多いため、TMPDIR と標準の一時フォルダも除外する
    scratch += [os.environ.get("TMPDIR"), tempfile.gettempdir()]
    local = os.environ.get("LOCALAPPDATA")
    if local:
        scratch.append(os.path.join(local, "Temp"))
    # プロジェクト自体が一時フォルダの下にある場合は、その中を一時ファイル扱いにしない
    project = os.environ.get("CLAUDE_PROJECT_DIR")
    in_project = bool(project) and relative_inside(target, project) is not None
    if not in_project and any(
        base and relative_inside(target, base) is not None for base in scratch
    ):
        return True

    relative = relative_inside(target, os.path.join(home_dir(), ".claude"))
    if relative is None:
        return False
    # worktree の中身はプロジェクトのソースなので、設定フォルダ扱いにしない
    parts = relative.split(os.sep)
    in_worktree = parts[0] == "worktrees" or any(
        pair == (".claude", "worktrees") for pair in zip(parts, parts[1:])
    )
    return not in_worktree


# {
#   "責務": {"check_edit": "規則1(主担当のソースコード編集)を判定する"},
#   "処理": ["サブエージェントの呼び出しは通す", "対象パスの拡張子を確かめる", "除外する場所でなければ拒否する"],
#   "引数": {"data": "フックの入力全体", "tool_input": "ツールの入力"},
#   "戻り値": {"reason": "拒否する場合は理由、通す場合は None"}
# }
def check_edit(data, tool_input):
    if data.get("agent_id"):
        return None
    path = tool_input.get("file_path") or tool_input.get("notebook_path")
    if not path:
        return None
    target = normalize(path, data.get("cwd") or "")
    # Windows は末尾の空白とピリオドを無視して保存するため、取り除いて判定する
    if not target.rstrip(" .").lower().endswith(SOURCE_EXTENSIONS):
        return None
    return None if is_exempt(target) else EDIT_REASON


# {
#   "責務": {"destination_words": "cp / mv などの区間から、コピー・移動の宛先の候補を集める"},
#   "処理": ["リダイレクトを取り除く", "命令名と -で始まる語を外す", "最後の語と -Destination の直後の語を宛先とする"],
#   "引数": {"segment": "命令名から始まる区間"},
#   "戻り値": {"words": "宛先の候補になる語の一覧。コピー元は含まない"}
# }
def destination_words(segment):
    cleaned = REDIRECT_ANY.sub(" ", segment)
    args = [
        word for word in WORD_TOKEN.findall(cleaned)[1:] if not word.startswith("-")
    ]
    return args[-1:] + DESTINATION_FLAG.findall(cleaned)


# {
#   "責務": {"strip_heredoc_bodies": "ヒアドキュメントの本文を取り除き、開始行だけを残す"},
#   "処理": ["<<区切り語 の開始行を残す", "区切り語の行が出るまでの行を捨てる", "<<- は字下げを許して区切り語を判定する"],
#   "引数": {"command": "実行するコマンドの文字列"},
#   "戻り値": {"text": "本文を取り除いたコマンドの文字列"}
# }
def strip_heredoc_bodies(command):
    kept = []
    terminator = None
    indented = False
    for line in command.split("\n"):
        if terminator is not None:
            # 本文の中の行。区切り語の行が出たら本文の終わり
            candidate = line.rstrip("\r")
            if (candidate.strip() if indented else candidate) == terminator:
                terminator = None
            continue
        kept.append(line)
        # 1 行に複数の <<  があっても、最初の区切り語だけを見る
        start = HEREDOC_START.search(line)
        if start:
            indented = start.group(1) == "-"
            terminator = start.group(3)
    return "\n".join(kept)


# {
#   "責務": {"quoted_replacement": "引用符の中身を、判定に使える語に置き換える"},
#   "処理": ["ソースのパスを含む引用符は、その語だけを空白で囲んで残す", "それ以外は位置を保つ印 _ に置き換える"],
#   "引数": {"match": "引用符で囲まれた文字列の一致"},
#   "戻り値": {"replacement": "置き換えた文字列"}
# }
def quoted_replacement(match):
    inner = match.group(0)[1:-1]
    paths = [word for word in WORD_TOKEN.findall(inner) if SOURCE_PATTERN.search(word)]
    if paths:
        return " " + " ".join(paths) + " "
    # 引数の位置がずれないように、印を残す
    return " _ "


# {
#   "責務": {"strip_quoted": "引用符の中の文字列を、書込みの判定から外す"},
#   "処理": ["引用符の組を見つけ、quoted_replacement で置き換える"],
#   "引数": {"text": "ヒアドキュメントを取り除いたコマンドの文字列"},
#   "戻り値": {"text": "引用符の中身を外した文字列"}
# }
def strip_quoted(text):
    return QUOTED.sub(quoted_replacement, text)


# {
#   "責務": {"write_targets": "Bash のコマンドから、ソースへの書込みの対象になるパスを集める"},
#   "処理": ["ヒアドキュメントの本文と引用符の中身を外す", "残りから sed -i / perl -i / tee / Set-Content などの区間を見つける", "リダイレクトの書込み先を見つける(引用符を外す前の文も見る)", "python の書込みを見つける", "cp / mv の宛先を見つける", "見つけた区間から、ソース拡張子の語を集める"],
#   "引数": {"command": "実行するコマンドの文字列"},
#   "戻り値": {"targets": "書込みの対象になるソースのパスの一覧。書込みが無ければ空"}
# }
def write_targets(command):
    body_free = strip_heredoc_bodies(command)
    plain = strip_quoted(body_free)
    segments = []
    for match in SED_SEGMENT.finditer(plain):
        if SED_INPLACE_FLAG.search(match.group(0)):
            segments.append(match.group(0))
    for match in PERL_SEGMENT.finditer(plain):
        if PERL_INPLACE_FLAG.search(match.group(0)):
            segments.append(match.group(0))
    segments += [match.group(0) for match in TEE_SEGMENT.finditer(plain)]
    segments += [match.group(0) for match in SET_SEGMENT.finditer(plain)]
    segments += [match.group(0) for match in NET_WRITE_SEGMENT.finditer(plain)]
    # python の書込み先はコードの文字列の中にあるため、本文も含めた元のコマンドから探す。
    # 呼び出しの有無だけは引用符の外で見て、git commit などの本文に隠れた語を拾わないようにする
    if PYTHON_CALL.search(plain) and PYTHON_WRITE.search(command):
        segments.append(command)

    targets = []
    # リダイレクトは書込み先の語だけを見る(読み取りの対象は見ない)。
    # 引用符が閉じていない語(don't など)の後ろにある書込みを落とさないため、外す前の文も見る
    for text in (plain, body_free):
        for match in REDIRECT_PATH.finditer(text):
            if SOURCE_PATTERN.search(match.group(1)):
                targets.append(match.group(1))
    for segment in segments:
        targets += [
            token
            for token in WORD_TOKEN.findall(segment)
            if SOURCE_PATTERN.search(token)
        ]
    # cp / mv などはコピー元を読むだけなので、宛先だけを見る
    for match in COPY_SEGMENT.finditer(plain):
        targets += [
            word
            for word in destination_words(match.group(0))
            if SOURCE_PATTERN.search(word)
        ]
    return targets


# {
#   "責務": {"check_bash": "規則2(Bash によるソースの書込み)を判定する"},
#   "処理": ["コマンドからソースへの書込みの対象を集める", "除外する場所でない対象があれば拒否する"],
#   "引数": {"data": "フックの入力全体", "tool_input": "ツールの入力"},
#   "戻り値": {"reason": "拒否する場合は理由、通す場合は None"}
# }
def check_bash(data, tool_input):
    command = tool_input.get("command")
    if not isinstance(command, str) or not command:
        return None
    base = data.get("cwd") or ""
    targets = write_targets(command)
    if any(not is_exempt(normalize(target, base)) for target in targets):
        return BASH_REASON
    return None


# {
#   "責務": {"read_frontmatter": "エージェント定義の frontmatter を読む"},
#   "処理": ["先頭の --- から次の --- までを取り出す", "字下げのない key: value を辞書にする"],
#   "引数": {"path": "定義ファイルのパス"},
#   "戻り値": {"fields": "frontmatter の項目。無ければ空の辞書"}
# }
def read_frontmatter(path):
    with open(path, encoding="utf-8-sig", errors="replace") as handle:
        lines = handle.read().splitlines()
    fields = {}
    if not lines or lines[0].strip() != "---":
        return fields
    for line in lines[1:]:
        if line.strip() == "---":
            break
        match = re.match(r"([A-Za-z][\w-]*)\s*:(.*)$", line)
        if match:
            fields[match.group(1)] = match.group(2).strip().strip("\"'").strip()
    return fields


# {
#   "責務": {"find_definition": "指定した型のエージェント定義を探す"},
#   "処理": ["CLAUDE_PROJECT_DIR(無ければ cwd)、利用者の順に agents フォルダを調べる", "frontmatter の name の一致を優先し、次にファイル名の一致を使う"],
#   "引数": {"name": "subagent_type の値", "cwd": "CLAUDE_PROJECT_DIR が無い場合の基準フォルダ"},
#   "戻り値": {"fields": "見つかった定義の frontmatter。無ければ None"}
# }
def find_definition(name, cwd):
    # cwd はサブフォルダに移ることがあるため、プロジェクトの根を指す環境変数を優先する
    project = os.environ.get("CLAUDE_PROJECT_DIR") or cwd
    roots = ([project] if project else []) + [home_dir()]
    for root in roots:
        folder = os.path.join(root, ".claude", "agents")
        if not os.path.isdir(folder):
            continue
        by_file = None
        for entry in sorted(os.listdir(folder)):
            if not entry.lower().endswith(".md"):
                continue
            fields = read_frontmatter(os.path.join(folder, entry))
            if fields.get("name") == name:
                return fields
            if entry[:-3].lower() == name.lower():
                by_file = fields
        if by_file is not None:
            return by_file
    return None


# {
#   "責務": {"model_family": "モデル名から sonnet / opus / haiku の系統を取り出す"},
#   "処理": ["小文字にして、系統の名前が含まれるかを順に調べる"],
#   "引数": {"model": "モデルの名前(例: sonnet、claude-sonnet-4)"},
#   "戻り値": {"family": "系統の名前。当てはまらなければ None"}
# }
def model_family(model):
    text = str(model or "").lower()
    for family in ("opus", "sonnet", "haiku"):
        if family in text:
            return family
    return None


# {
#   "責務": {"counts_path": "セッションごとの呼び出し回数ファイルの場所を返す"},
#   "処理": ["セッション ID の使えない文字を _ に置き換える", "一時フォルダの下の assam_delegate_counts に置く"],
#   "引数": {"session_id": "セッション ID"},
#   "戻り値": {"path": "回数を保存するファイルのパス"}
# }
def counts_path(session_id):
    safe = re.sub(r"[^\w.-]", "_", str(session_id))
    return os.path.join(tempfile.gettempdir(), "assam_delegate_counts", safe + ".json")


# {
#   "責務": {"load_counts": "保存済みの呼び出し回数を読む"},
#   "処理": ["ファイルが無ければ空の回数にする", "読めない、壊れている場合は None を返す(拒否に使うため)", "値が整数でないものは捨てる"],
#   "引数": {"path": "回数ファイルのパス"},
#   "戻り値": {"counts": "系統ごとの呼び出し回数の辞書。読めない場合は None"}
# }
def load_counts(path):
    try:
        with open(path, encoding="utf-8") as handle:
            loaded = json.load(handle)
    except FileNotFoundError:
        return {}
    except Exception:
        # 回数が分からないまま通すと上限を越えるため、呼び出し側で拒否する
        return None
    if not isinstance(loaded, dict):
        return None
    return {key: value for key, value in loaded.items() if isinstance(value, int)}


# {
#   "責務": {"save_counts": "呼び出し回数を保存する"},
#   "処理": ["保存先のフォルダを作る", "JSON として書く", "書けたかを返す"],
#   "引数": {"path": "回数ファイルのパス", "counts": "系統ごとの呼び出し回数の辞書"},
#   "戻り値": {"saved": "保存できたら True、失敗したら False"},
#   "副作用": {"ファイル": "回数ファイルを上書きする"},
#   "エラー": "書込みに失敗しても例外を外へ出さず False を返す(呼び出し側で保守的に拒否する)"
# }
def save_counts(path, counts):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(counts, handle)
    except Exception:
        return False
    return True


# {
#   "責務": {"check_quota": "規則3(sonnet / opus の呼び出し上限)を判定し、通す場合は回数を増やす"},
#   "処理": ["系統が上限を持たなければ通す", "回数が読めなければ拒否する", "今までの回数が上限に達していれば拒否する", "通す場合は回数を 1 増やして保存する", "保存できなければ拒否する"],
#   "引数": {"data": "フックの入力全体", "model": "呼び出しで使うモデルの名前"},
#   "戻り値": {"reason": "拒否する場合は理由(現在の回数と上限を含む)、通す場合は None"},
#   "副作用": {"ファイル": "セッションの回数ファイルを更新する"}
# }
def check_quota(data, model):
    family = model_family(model)
    if family not in MODEL_LIMITS:
        return None
    limit = MODEL_LIMITS[family]
    path = counts_path(data.get("session_id") or "default")
    counts = load_counts(path)
    if counts is None:
        return QUOTA_STATE_REASON.format(path=path)
    used = counts.get(family, 0)
    if used >= limit:
        return QUOTA_REASON.format(family=family, used=used, limit=limit)
    counts[family] = used + 1
    if not save_counts(path, counts):
        return QUOTA_SAVE_REASON
    return None


# {
#   "責務": {"check_agent": "規則4(サブエージェントのモデル指定と上限)を判定する"},
#   "処理": ["model が指定されていれば上限を確かめる", "fork、プラグインの型は通す", "汎用の型は拒否する", "定義ファイルがあれば、その model で上限を確かめる", "定義があって model が無ければ拒否する"],
#   "引数": {"data": "フックの入力全体", "tool_input": "ツールの入力"},
#   "戻り値": {"reason": "拒否する場合は理由、通す場合は None"}
# }
def check_agent(data, tool_input):
    model = tool_input.get("model")
    if model:
        return check_quota(data, model)
    name = tool_input.get("subagent_type")
    if name in GENERIC_TYPES:
        return AGENT_REASON
    if name == "fork" or ":" in name:
        return None
    fields = find_definition(name, data.get("cwd") or "")
    # 定義ファイルが無い型は組み込みとみなして通す
    if fields is None:
        return None
    if fields.get("model"):
        # 定義の model で使われるため、上限はその系統で数える
        return check_quota(data, fields["model"])
    return AGENT_REASON


# {
#   "責務": {"main": "フックの入力を読み、拒否する場合だけ JSON を出力する"},
#   "処理": ["利用者の逃げ道の環境変数を確認する", "利用者側に同じフックがあれば任せる", "stdin を UTF-8 の JSON として読む", "ツールに応じた規則で判定する", "拒否の理由があれば出力する"],
#   "引数": {},
#   "戻り値": [],
#   "副作用": {"stdout": "拒否する場合に permissionDecision の JSON を書く"}
# }
def main():
    if os.environ.get("CLAUDE_ALLOW_DIRECT_IMPL") == "1":
        return
    # 利用者の端末に同じフックがある場合はそちらに任せる（端末固有の除外を保ち、二重に拒否しない）
    user_hook = os.path.join(home_dir(), ".claude", "hooks", "delegate_impl.py")
    if os.path.isfile(user_hook) and not os.path.samefile(user_hook, __file__):
        return
    data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig", "replace"))
    tool = data.get("tool_name")
    tool_input = data.get("tool_input")
    if not isinstance(tool_input, dict):
        return

    reason = None
    if tool in EDIT_TOOLS:
        reason = check_edit(data, tool_input)
    elif tool in BASH_TOOLS:
        reason = check_bash(data, tool_input)
    elif tool in AGENT_TOOLS:
        reason = check_agent(data, tool_input)

    if reason:
        output = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        }
        sys.stdout.write(json.dumps(output, ensure_ascii=True))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # フック自体の不具合で作業を止めない
        pass
