# Python Certificate Check

Language: [日本語](../../jp/設計/Python証明書対応確認.md) | English

Target Issue: #28 ([P0] Update pip / certifi / uv / sigstore as part of the Python certificate incident response). Related: [Distribution and Supply-Chain Security](supply-chain.md).

## Summary

Of the 8 completion criteria in Issue #28, **6 are met and 2 are not met**. In the two Python runtimes in this container, pip is 26.3.1 and certifi is 2026.11.20. The target emSign ECC Root CA - G3 is absent from all three CA stores in use (the runtime certifi, the certifi bundled with pip, and the OS store). The unmet items are the check of "all Python environments in use" and the reflection of certifi in CI and distribution artifacts. This document records the check; it does not change any configuration in the repository.

## 1. Environments Checked

| Target | Python | pip | certifi | Location at check time |
| --- | --- | --- | --- | --- |
| `/usr/local/bin/python` (default `python`) | 3.13.18 | 26.3.1 | 2026.11.20 | `/usr/local/lib/python3.13/site-packages/` |
| `/usr/bin/python3` | 3.13.18 | 26.3.1 | 2026.11.20 | `/usr/local/lib/python3.13/dist-packages/` |
| certifi bundled with pip (for TLS) | - | - | 2026.10.23 | `/usr/local/lib/python3.13/site-packages/pip/_vendor/certifi/` |

- Before the update, the state was pip 24.0 (Debian package, `/usr/lib/python3/dist-packages`) and certifi 2026.10.18 (`/root/.local`).
- The repository has 0 venvs (`pyvenv.cfg`). Developer machines and Docker images outside this container were not checked.
- uv was `/root/.local/bin/uv` at 0.11.32. The sigstore Python package was not installed.

## 2. CA Bundles and Trust Stores Referenced

| Source | Actual file | Root count | emSign ECC Root CA - G3 | AAA Certificate Services |
| --- | --- | --- | --- | --- |
| `certifi.where()` (runtime) | `/usr/local/lib/python3.13/site-packages/certifi/cacert.pem` | 113 | absent | absent |
| certifi bundled with pip | `/usr/local/lib/python3.13/site-packages/pip/_vendor/certifi/cacert.pem` | 118 | absent | absent |
| OS trust store | `/etc/ssl/certs/ca-certificates.crt` | - | 0 matches for `emSign` | - |

- The basis for the judgment is the SHA-256 constant in `tools/check_pip_ca_bundle.py`. `BLOCKED_ROOT_SHA256` identifies emSign ECC Root CA - G3.
- The runtime certifi still contains `emSign Root CA - G1` (eMudhra). Issue #28 does not name the target chain, so it cannot be confirmed from the Issue whether G1 is part of the target.
- Only the bundle contents were checked. A TLS connection through the target chain was not attempted.

## 3. Judgment for Each Completion Criterion

| # | Completion criterion (Issue #28) | Judgment | Basis and scope |
| --- | --- | --- | --- |
| 1 | pip is updated in all Python environments in use | Not met (reason: the full set of environments cannot be listed or checked) | The two runtimes in this container have pip 26.3.1. The pip in CI is pinned to 26.2.2 (section 4). Developer machines and external environments were not checked. |
| 2 | certifi is updated | Met | The two runtimes in this container have 2026.11.20 (target: 2026.10.19 or later). The one bundled with pip is 2026.10.23. |
| 3 | The actual CA bundle / trust store of existing installations is checked | Met | As in section 2, the actual files behind `certifi.where()`, the certifi bundled with pip, and the OS trust store were checked. |
| 4 | Target certificate chains are confirmed as untrusted in the environments in use | Met (bundle contents checked; no TLS connection attempted) | emSign ECC Root CA - G3, which `tools/check_pip_ca_bundle.py` targets, is absent from both the runtime and the pip-bundled certifi. G1 remains in the runtime (section 5). |
| 5 | uv usage is updated, or confirmed unused | Met (unused in the repository) | `pyproject.toml`, `.github/workflows/`, `tools/`, and `*.sh` contain no uv references or invocations. The uv 0.11.32 in this container is below 0.13.4, but the repository does not use it, so it was not updated. |
| 6 | sigstore usage is updated, or confirmed unused | Met (the Python sigstore package is unused) | sigstore is not installed and the repository has no reference to it. However, the release attestation uses a GitHub Action (section 4), so section 5 asks for a decision on how to treat it. |
| 7 | Reflected in CI / build / distribution | Not met (reason: certifi in CI and the distribution artifacts cannot be verified) | CI (`ci.yml` and `release.yml`) pins pip 26.2.2 by URL and sha256. CI does not pin certifi. `python -m build` is unpinned. Distribution artifacts are not yet released ([Distribution and Supply-Chain Security](supply-chain.md)). |
| 8 | Tests are run and show no regression from the update | Met | `python -m pytest -q` reports 961 passed and 4 skipped. `tests/test_pip_ca_bundle.py` reports 6 passed. |

## 4. Pins and Usage in the Repository (Result of Step 3)

- Counts: 2 pip pins, 0 certifi pins, 0 uv uses, and 0 uses of the sigstore Python package.
- Locations: `.github/workflows/ci.yml` line 29 and `.github/workflows/release.yml` line 36 pin pip 26.2.2 by wheel URL and sha256. 26.2.2 equals the lower bound of the requirement, so no update was judged necessary.
- Location: `.github/workflows/ci.yml` line 30 has a step that inspects the CA file bundled with pip (`tools/check_pip_ca_bundle.py`).
- No updates were made in this work. Pinning certifi in CI is a separate task.

## 5. Unmet Items and Open Questions

- Criterion 1: developer machines, external environments, Docker images, and distribution runtimes were not checked. Each needs the same check.
- Criterion 7: a decision is needed on whether to pin certifi in CI or to record the certifi version CI actually uses. Distribution artifacts (wheel, sdist, Release assets) are not yet released, so they were not checked.
- Decision needed: `actions/attest-build-provenance` and `gh attestation verify` in `release.yml` rely on Sigstore infrastructure. Whether they count as "sigstore usage" under Issue #28 is for the user to decide.
- Target chain definition: the target follows the constant in `tools/check_pip_ca_bundle.py` (emSign ECC Root CA - G3). Issue #28 alone does not settle whether G1 is included.
- Environment change: pip was updated with `pip install --ignore-installed --break-system-packages`. This change applies only to this container and is not part of the repository.
