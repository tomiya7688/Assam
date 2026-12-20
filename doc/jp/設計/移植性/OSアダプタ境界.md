# OSアダプタ境界（処理系の移植性）

言語: 日本語（正本）

## 0. 要約

- **目的**: ASSAM処理系を多くのOS・CPU・実行環境へ移植するとき、OS依存の機能を「アダプタ」の背後へ分離し、Core意味論を変えない境界を定めます。
- **状態**: 提案（設計レビュー前）。実装・コード変更は含みません。
- **最終確認日**: 2026-12-18
- **関連**: Issue #70（受け入れ条件「OS依存機能をadapterへ分離」）、#14、#15、#64、#65、#66、#68、#69。[Core意味論](../Core意味論.md)、[ランタイムhelper契約](../ランタイムhelper契約.md)、[追加実行系](../追加実行系.md)。
- **範囲外**: support matrix、tier、CI、配布署名、小規模CPUの評価、各移植WPの優先順位は別文書で扱います。

## 1. 問題と目標

処理系を別の環境へ移すとき、OSの機能（ファイル、端末、時計、環境変数、子プロセス）に触れる箇所が実装へ散らばっていると、環境ごとに意味が変わりかねません。目標は次の3つです。

1. OS依存の箇所を一覧し、1つのインターフェース（アダプタ）の背後へ寄せる。
2. ファイルと端末が無い環境（no-std相当）でも、Coreの実行だけは動く構成にする。
3. どのアダプタ実装でも、同じプログラムと入力から同じ観測結果になることを不変条件として明記する。

## 2. Core意味論の不変条件

アダプタが変えてはならない事項です。正本は[Core意味論](../Core意味論.md)で、ここは移植の観点での再掲です。

| 項目 | 不変条件 |
| --- | --- |
| 整数 | レジスタは64bit符号なしビット列。加減乗は modulo 2^64。符号付き命令は2の補数。ホストのワード幅（32/64bit）に依存しない |
| endian | メモリ上の多バイト値は little-endian。ホストのendianに依存しない |
| 整列 | 非整列アクセスを許可する。ホストが整列を要求しても、結果は同じでなければならない |
| メモリ | byte-addressed、ゼロ初期化、サイズは `memory_bytes`（インスタンスパラメータ）。範囲外は trap |
| trap | trapした命令は副作用を残さない（検査してからcommit） |
| 隠れ状態 | なし。アダプタ経由の時刻・乱数・環境変数などを、命令の意味へ暗黙に混ぜない |
| 決定性 | 同じ（プログラム、入力、`memory_bytes`、ステップ上限、登録helper）から、同じ観測結果（レジスタ、メモリ、停止理由）が得られる。ただし、`Clock`・`Environment`・`ToolRunner` の能力を使う実行は、この保証の対象外とし、conformanceの対象にしない（§7） |

アダプタの責務は「Coreの外側」に限ります。命令の意味・trap種別・レジスタ規約の定義は、アダプタに持たせません。

## 3. OS依存機能の棚卸し

2026-12-18時点のPython参照実装を `grep` で調べた結果です。動作は実行していません。

| 機能 | 現在の所在 | 所見 |
| --- | --- | --- |
| ファイルの読み書き | `assam/cli.py`（`Path.read_text`、`write_text`、IR JSONの`read`）、`assam/target_coverage.py`（同梱レジストリJSONを`Path(__file__)`基準で読む） | CLIとデータ読込に限られ、`vm.py`には無い |
| 標準出力・標準エラー | `assam/cli.py`（`print`、`sys.stderr`） | 同上 |
| 端末（terminal） | `assam/terminal.py`、`vm.py` の`TerminalBus` | 名前は端末だが、実体はメモリ内のメッセージ配送で、OSの端末には触れない |
| 子プロセス・時計・環境変数 | `assam/conformance_runner.py` の `_observe`（外部実装を指定したときの `subprocess.run`）。時計と環境変数は該当なし | 外部実装のconformance実行で使用中。ターゲットツール連携でも必要になる（§4） |
| 整数幅・メモリ | `assam/core_vm.py` | `MODULO = 2**64` を全結果へ適用しています（P-1で確認済み）。メモリは辞書です（§6.4） |

ターゲットツール（外部のコンパイラやアセンブラ）の実行は、ターゲット変換側の機能で、処理系本体のCoreとは別です。ここでは「ホストのOSでしか動かない機能」として扱います。

## 4. 層構造

```mermaid
flowchart TB
    subgraph Core["Core（アダプタ無し・純粋）"]
        Parser["parser / assembler"]
        VM["VM（命令の意味）"]
        Analyzer["analyzer / translator"]
    end
    subgraph Port["アダプタ・インターフェース（Coreの外側）"]
        Mem["MemoryProvider"]
        Src["SourceStore / ArtifactStore"]
        Con["Console"]
        Clk["Clock"]
        Env["Environment"]
        Proc["ToolRunner"]
        Hc["HelperProvider"]
    end
    subgraph Impl["アダプタ実装（環境ごと）"]
        Posix["POSIX / Windows"]
        Wasi["WASI / browser"]
        Rtos["RTOS / bare metal"]
        Nostd["no-std（全て無し）"]
    end
    Core --> Port
    Port --> Posix
    Port --> Wasi
    Port --> Rtos
    Port --> Nostd
```

- **Core層**は、バイト列・数値・文字列だけを入出力し、OSを呼びません。parser、VM、analyzer、translatorがここです。
- **アダプタ・インターフェース**は、Coreの外から必要な機能を要求する抽象です。能力（capability）単位で、無い能力は「無い」と表明できます。
- **アダプタ実装**は、環境ごとに用意します。Coreはどの実装が付いているかを知りません。

## 5. アダプタ・インターフェース

コードは書かず、操作を散文で定義します。名前は設計上の仮称です。

### 5.1 共通規則

- すべての操作は、成功値か「失敗理由」を返します。例外の型は規定せず、失敗理由は固定の列挙（`unsupported`、`not_found`、`permission`、`io_error`、`limit_exceeded`、`invalid_argument`）で表します。
- 能力の有無は `capabilities()` で問い合わせます。未対応の操作は `unsupported` を返し、黙って別の動作に置き換えません。
- アダプタ操作の失敗は、Coreの命令のtrapとは別物です。Coreの外（CLI、読込）で報告し、命令実行中のCoreの状態を変えません。
- 秘密（環境変数、パス内の個人情報）は、ログや観測結果へ自動で含めません。

### 5.2 操作

| 能力 | 操作（引数 → 戻り値） | 役割 |
| --- | --- | --- |
| 全体 | `capabilities()` → 能力名の集合 | 利用可能な能力（`memory`、`source_store`、`artifact_store`、`console`、`clock`、`environment`、`tool_runner`、`helpers`）を返す |
| 全体 | `host_info()` → `{word_bits, byte_order, page_size?}` | 診断専用。Coreの意味には使わない（§7） |
| MemoryProvider | `allocate(size)` → 領域またはエラー | `memory_bytes` 分のゼロ初期化済み連続領域を確保する。確保できなければ `limit_exceeded` |
| MemoryProvider | `read(region, offset, length)` → バイト列 | 範囲検査はCore側で済んでいる前提で、素のバイトを返す |
| MemoryProvider | `write(region, offset, bytes)` → なし | 同上。多バイト値のendian変換は呼び側（Core）が行う |
| MemoryProvider | `release(region)` → なし | 領域を解放する |
| SourceStore | `read_bytes(locator)` → バイト列 | ソース、IR JSON、同梱データ（レジストリ等）を読む。`locator`は不透明な識別子で、パスとは限らない |
| ArtifactStore | `write_bytes(locator, bytes)` → なし | 生成物（変換結果、レポート）を書く。無い環境では`unsupported` |
| Console | `write(stream, bytes)` → なし | `stream`は`out`か`err`。端末が無ければ`unsupported`か、バッファへ蓄積する実装を選ぶ |
| Console | `read_line(max_bytes)` → バイト列またはEOF | 対話入力が必要な機能だけが使う。Coreの命令は使わない |
| Clock | `monotonic_ns()` → 整数 | 経過時間の計測専用（タイムアウト、性能測定）。命令の意味に使わない |
| Clock | `wall_time()` → 整数 | 記録の時刻表示専用。決定性が必要な試験では固定値の実装を差す |
| Environment | `get(name)` → 文字列または無し | 設定の読取専用。許可された名前の集合だけを返し、一覧化はしない |
| ToolRunner | `run(argv, stdin_bytes, limits)` → `{exit_code, stdout, stderr}` | ターゲットツールの実行。`limits`は時間・出力サイズの上限。許可リスト外の実行ファイルは拒否する |
| HelperProvider | `lookup(number)` → helper実装または無し | [ランタイムhelper契約](../ランタイムhelper契約.md)の登録helperを引く。無ければ`unknown_helper` trapの根拠になる |

`HelperProvider` は、`hcall`の解決先をアダプタ側から差し込めるようにする入口です。helperの呼出規約・clobber・status規則は、契約書のとおりCore側で固定し、アダプタが変えません。

### 5.3 Coreとの接続点

- VMの入力は `memory_bytes`・初期メモリ（`memory.segments`）・登録helper・ステップ上限です。VMは `MemoryProvider` と `HelperProvider` だけを使います。
- parser・analyzer・translatorは、`SourceStore` から得たバイト列を読み、結果を戻り値として返します。ファイルへ書く操作はCLIの層に置き、`ArtifactStore` を使います。
- 現在の`TerminalBus`は、OS端末ではなくメモリ内の仕組みです。Coreに残すか、アダプタ外の拡張機能として扱うかは未決事項です（§9）。

## 6. 数値・メモリの移植規則

### 6.1 endiannessとアラインメント

- Coreのメモリ表現は little-endian と定めています。ビッグエンディアンのホスト（s390x、一部のPPC、SPARC等）でも、`read`/`write`の多バイト値は、Core側でバイト単位に分解・合成します。ホストのネイティブ型を直接メモリへキャストしません。
- **命令の原子性（決定）**: メモリ命令は、Coreが有効アドレスと全バイト範囲（`ea` から `ea + 幅 - 1`）を先に検査します。範囲外なら、アダプタの `read`/`write` を1回も呼ばずに trap します。範囲内なら、`write` を1回で全バイト書きます。`MemoryProvider.write` は「全量成功」か「状態を変えずに失敗」のどちらかで、部分書込みを禁止します。`read` も部分結果を返さず、全量成功か失敗のどちらかです。
- 非整列アクセスは常に許可されるため、整列を要求するホスト（一部のARM、MIPS、SPARC）の実装は、バイト単位または整列済みの小片の合成で実現します。性能の低下は許容し、結果は変えません。

### 6.2 ワード幅（32/64bit）

- レジスタは64bitです。32bitホストでは、64bit値を2ワード（上位・下位）で保持し、加減乗・比較・シフトを複数ワード演算で実装します。`mulhu`/`mulhs`（128bit積の上位）も同じ方針です。
- アドレスは64bitの有効アドレス `ea = (rbase + sext(off)) mod 2^64` です。判定は符号なしの範囲比較（`0 <= ea < memory_bytes`）で行い、言語の剰余演算の符号規則に依存しません。32bitホストでは、`ea` が `memory_bytes` 以上なら trap とします。`memory_bytes` 自体がホストのアドレス空間を超える場合は、`MemoryProvider.allocate` が `limit_exceeded` を返します。ホスト都合でアドレスを切り詰めて別の位置へ折り返すことは禁止します。

### 6.3 整数演算

- 加減乗は modulo 2^64、シフト量は `rs2 & 63` です。ホストの整数がオーバーフロー時に未定義動作や例外を起こす言語（C、Rust のデバッグ版など）では、wrapping演算・明示マスクを使います。
- 任意精度整数を持つ言語（Pythonなど）では、各命令の結果を 2^64 の剰余へ落とすことを不変条件とします。Python参照実装は `assam/core_vm.py` の `MODULO = 2**64` で、結果と有効アドレスを剰余しています（P-1で確認）。
- 除算は、0除算を trap にし、`MIN / -1 = MIN` を含む符号付き規則をCore意味論どおり実装します。ホストの`/`や`%`の挙動（0方向への丸め、床丸めなど）に依存させません。

### 6.4 メモリ制約

- `memory_bytes` はインスタンスパラメータで、アダプタが上限を決めます。要求が上限を超えた場合は実行前に拒否し、実行途中の枯渇でCoreの状態を壊しません。
- **実行中のアダプタ失敗（決定）**: 実行開始後に `read`/`write` が失敗（I/O・メモリ不足など）した場合は、命令の trap ではなく、停止理由 `host_failure` でインスタンスを中断します。この停止の後のレジスタ・メモリは観測結果として扱わず、conformanceの比較対象にしません。停止理由と失敗理由（§5.1の列挙）は必ず返します。命令の途中で障害が起きても、その命令の書込みは適用しません（§6.1の全量成功の規則）。ただし、`allocate` で `memory_bytes` を確保済みの領域は、実行中の `write` 失敗を通常時には起こさせない実装を推奨します。
- `TerminalBus` などの端末相当は、Coreの命令を増やさず、アダプタ外の拡張として扱います（§9 P-2）。
- 疎なメモリ表現（辞書など）を使う実装は許容しますが、未書込みの位置はゼロとして読め、範囲外は trap とします。
- ステップ上限・出力サイズ上限など、資源の制限は実行インスタンスの入力として扱い、Core意味論の外に置きます。上限到達は「停止理由」であり、命令のtrapとは区別します。

## 7. 診断と意味の分離

`host_info()`（ワード幅・byte order）は、ログや診断の表示専用です。命令の意味・trap・観測結果の分岐に使ってはなりません。分岐に使うと、環境ごとの意味差が混入するためです。conformanceは、複数のアダプタ実装で同じ観測結果になることで確認します（§8）。

## 8. 環境の区分と期待する構成

| 区分 | 例 | 使える能力 | 備考 |
| --- | --- | --- | --- |
| フル | Windows、Linux、macOS、BSD | 全て | CLI、ツール連携を含む |
| 制限付きホスト | WASI、browser、Android、iOS | 一部（ファイルや子プロセスが制限される） | `ToolRunner`は`unsupported`にしてよい |
| RTOS・組込み | FreeRTOS、Zephyr、NuttX 等 | 多くは`MemoryProvider`、`HelperProvider`、`Console`の一部 | 動的確保が無ければ静的領域を`allocate`が返す |
| no-std相当 | bare metal、UEFI、カーネル内 | `MemoryProvider`と`HelperProvider`（登録が空でもよい）のみ。ファイル・端末・時計・環境変数・子プロセスは無し | プログラムは埋込みバイト列で与え、結果はメモリまたは戻り値で返す |

no-std相当の最小構成は、「プログラム（バイト列）と初期メモリを受け取り、停止理由とメモリ・レジスタを返す」VM（`HelperProvider`は空の登録でもよい）だけです。この構成で、共有conformanceの実行系試験が通ることを、移植の最低条件とします。parser・analyzer・translatorなど、文字列処理や大きな補助データを要する機能は、アダプタが揃う環境でのみ提供し、提供の有無を後続のsupport matrixへ記録します（#70の別WP）。

## 9. 未決事項

| ID | 内容 | 現時点の扱い |
| --- | --- | --- |
| P-1 | （解決）Python参照実装のmask処理 | `assam/core_vm.py` の `MODULO = 2**64` が、結果と有効アドレスの全箇所に適用されていることを確認（`grep -n MODULO assam/core_vm.py`、128〜250行）。`assam/vm.py` は命令の意味を持たない。 |
| P-2 | （決定）`TerminalBus` の位置 | Core v1に端末命令が無いため、Coreには含めず、アダプタ外の拡張（Console能力の利用者）とする。理由: Coreの意味論を端末の有無で変えないため。 |
| P-3 | アダプタの粒度（能力ごとの細分化か、1つのホスト・インターフェースか） | 本書は能力ごとの細分化を提案。言語ごとの自然さ（Go、Rust、Java）を確認して決める |
| P-4 | `ToolRunner`の許可リストの管理方法（誰が、どの形式で、署名と関連づけるか） | #66・#68のターゲットツール設計と合わせて決める |
| P-5 | 32bitホストでの複数ワード演算の性能・コード量の許容範囲 | 小規模CPUの評価（#70の別項目）の結果で決める |
| P-6 | アダプタ失敗理由の列挙の確定（`io_error`の細分化など） | 実装WPの前に決定ログへ記録する |
| P-7 | 英語版（`doc/en/design/`）の作成 | 本書は日本語のみ。プロジェクトの規則に従い、設計承認後に同じ変更で追加する |
| P-8 | 文書検査（`Check-Docs.ps1`）の実行 | 本書の作成時には未実行。目次（`設計/README.md`）への追加とあわせて実施する |

## 10. 関連

- [Core意味論](../Core意味論.md): 不変条件の正本。
- [ランタイムhelper契約](../ランタイムhelper契約.md): `HelperProvider`の呼出規約。
- [追加実行系](../追加実行系.md): Java VM・Rust VMの共通設計制約。
- [実装計画](../実装計画.md): WPの選択と前提条件。
