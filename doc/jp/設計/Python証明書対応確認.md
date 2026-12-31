# Python証明書対応確認

言語: 日本語 | [English](../../en/design/python-cert-check.md)

対象Issue: #28（[P0] Python証明書インシデント対応として pip / certifi / uv / sigstore を更新する）。関連: [配布と供給網](配布と供給網.md)。

## 要約

Issue #28 の完了条件8件のうち、**6件を満たし、2件を満たさない**と判定した。この容器の Python runtime 2件では pip 26.3.1、certifi 2026.11.20 を確認した。対象の emSign ECC Root CA - G3 は、実利用の CA bundle 3種（runtime の certifi、pip 同梱 certifi、OS 側ストア）に含まれないことを確認した。未達は「利用する全環境」の確認と、CI・配布物での certifi 反映の2件である。この文書は確認結果の記録であり、リポジトリ内の設定は変更していない。

## 1. 確認した環境

| 対象 | Python | pip | certifi | 確認時点の場所 |
| --- | --- | --- | --- | --- |
| `/usr/local/bin/python`（既定の `python`） | 3.13.18 | 26.3.1 | 2026.11.20 | `/usr/local/lib/python3.13/site-packages/` |
| `/usr/bin/python3` | 3.13.18 | 26.3.1 | 2026.11.20 | `/usr/local/lib/python3.13/dist-packages/` |
| pip が TLS 用に同梱する certifi | - | - | 2026.10.23 | `/usr/local/lib/python3.13/site-packages/pip/_vendor/certifi/` |

- 更新前の状態は、pip 24.0（Debian パッケージ版、`/usr/lib/python3/dist-packages`）と certifi 2026.10.18（`/root/.local`）だった。
- repo 内の venv（`pyvenv.cfg`）は 0 件だった。この容器の外にある開発者の端末や Docker image は確認していない。
- uv は `/root/.local/bin/uv` が 0.11.32 だった。sigstore の Python パッケージはインストールされていなかった。

## 2. 参照した CA bundle と trust store

| 参照元 | 実ファイル | 登録数 | emSign ECC Root CA - G3 | AAA Certificate Services |
| --- | --- | --- | --- | --- |
| `certifi.where()`（runtime） | `/usr/local/lib/python3.13/site-packages/certifi/cacert.pem` | 113 | 不在 | 不在 |
| pip 同梱 certifi | `/usr/local/lib/python3.13/site-packages/pip/_vendor/certifi/cacert.pem` | 118 | 不在 | 不在 |
| OS 側ストア | `/etc/ssl/certs/ca-certificates.crt` | - | 検索 0 件（`emSign` の文字列） | - |

- 判定の根拠は `tools/check_pip_ca_bundle.py` の SHA-256 定数である。`BLOCKED_ROOT_SHA256` が emSign ECC Root CA - G3 を指す。
- runtime の certifi には `emSign Root CA - G1`（eMudhra）が残っている。Issue #28 の本文には対象チェーンの名前がなく、G1 がこの対象に含まれるかは確定できていない。
- バンドルの内容を確認しただけで、対象チェーンで実際に TLS 接続して拒否されるかは試していない。

## 3. 完了条件ごとの判定

| # | 完了条件（Issue #28） | 判定 | 根拠と範囲 |
| --- | --- | --- | --- |
| 1 | 利用する全Python環境で pip 更新済み | 満たさない（理由: 全環境は列挙も確認もできない） | この容器の2 runtime が pip 26.3.1。CI の pip は 26.2.2 に固定済み（第4節）。利用者の端末や外部環境は未確認。 |
| 2 | certifi 更新済み | 満たした | この容器の2 runtime が 2026.11.20（目標 2026.10.19 以上）。pip 同梱は 2026.10.23。 |
| 3 | 既存インストールの実 CA bundle / trust store を確認済み | 満たした | 第2節のとおり、`certifi.where()` の実ファイル、pip 同梱 certifi、OS 側ストアを確認した。 |
| 4 | 問題対象の証明書チェーンが実利用環境で信頼されないことを確認済み | 満たした（バンドル内容の確認。TLS 接続の試行はしていない） | `tools/check_pip_ca_bundle.py` が対象とする emSign ECC Root CA - G3 は、runtime と pip 同梱の両方で不在。G1 は runtime に残る（第5節）。 |
| 5 | uv 使用箇所は更新済み、または未使用確認済み | 満たした（リポジトリ内は未使用） | `pyproject.toml`、`.github/workflows/`、`tools/`、`*.sh` に uv の指定・呼び出しはなかった。この容器の uv 0.11.32 は 0.13.4 未満だが、リポジトリは使っていないため更新していない。 |
| 6 | sigstore 使用箇所は更新済み、または未使用確認済み | 満たした（Python の sigstore パッケージは未使用） | sigstore は未インストールで、リポジトリ内に指定はなかった。ただし release の attestation は GitHub Action（第4節）を使うため、扱いは第5節で判断を求める。 |
| 7 | CI / build / distribution にも反映済み | 満たさない（理由: certifi の CI 反映と配布物の確認ができない） | CI（`ci.yml`、`release.yml`）は pip 26.2.2 を URL と sha256 で固定済み。一方、CI の certifi は固定されていない。`python -m build` は無固定。配布物は未リリース（[配布と供給網](配布と供給網.md)）。 |
| 8 | テストを実行し、更新による回帰がない | 満たした | `python -m pytest -q` が 961 passed、4 skipped。`tests/test_pip_ca_bundle.py` は 6 passed。 |

## 4. リポジトリ内の固定・使用箇所（手順3の結果）

- 件数: pip の固定 2 件、certifi の固定 0 件、uv の使用 0 件、sigstore の Python パッケージ使用 0 件。
- 場所: `.github/workflows/ci.yml` 29行目と `.github/workflows/release.yml` 36行目で、pip 26.2.2 を wheel URL と sha256 で固定している。26.2.2 は要件の下限と同じで、更新は不要と判断した。
- 場所: `.github/workflows/ci.yml` 30行目に、pip 同梱の CA ファイルを確認するステップ（`tools/check_pip_ca_bundle.py`）がある。
- 更新は今回の作業では行っていない。CI の certifi 固定は別の作業とする。

## 5. 未達と未解決点

- 完了条件1: 利用者の端末、開発者の環境、Docker image、配布用 runtime は確認できていない。それぞれで同じ確認を行う必要がある。
- 完了条件7: CI で certifi を固定するか、CI が使う certifi を実行時に記録するか、の判断が必要である。配布物（wheel、sdist、Release asset）は未リリースのため、確認は未実施である。
- 判断が必要な点: `release.yml` の `actions/attest-build-provenance` と `gh attestation verify` は Sigstore の基盤を使う。Issue の「sigstore 使用」に含めるかどうか、利用者の判断を待つ。
- 対象チェーンの定義: 対象は `tools/check_pip_ca_bundle.py` の定数（emSign ECC Root CA - G3）に従った。G1 を対象に含めるかは、Issue #28 の本文だけでは決められない。
- 環境の変更: pip の更新は `pip install --ignore-installed --break-system-packages` で行った。この変更はこの容器だけに効き、リポジトリには含まれない。
